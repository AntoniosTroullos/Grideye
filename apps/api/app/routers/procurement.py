"""Raw-material cost model for grid equipment (cost-v1): should-cost, sensitivities, price clauses."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth.access import Principal
from ..auth.service import get_principal
from ..procurement import cost_model as cm
from ..procurement import decision as dec
from ..procurement import forecast as fc
from ..procurement import scenarios as sc

router = APIRouter(tags=["procurement"])


def _inputs(live: bool) -> dict:
    if not live:
        return {"prices": None, "fx_usd_per_eur": None, "live": None}
    data = cm.live_prices()
    fx = data["fx"]["value"] if data.get("fx") else None
    return {"prices": data["prices"], "fx_usd_per_eur": fx, "live": {"fx": data.get("fx"), "errors": data["errors"]}}


@router.get("/procurement/materials")
def materials(live: bool = True, p: Principal = Depends(get_principal)):
    p.require("events:read")
    inp = _inputs(live)
    out = []
    for m in cm.MATERIALS.values():
        q = (inp["prices"] or {}).get(m.key)
        out.append({"key": m.key, "label": m.label, "price": q["price"] if q else m.price, "unit": f"{m.currency}/t",
                    "data_origin": q["data_origin"] if q else m.data_origin, "source": q["source"] if q else m.source,
                    "as_of": q["as_of"] if q else m.as_of})
    return {"model_version": cm.MODEL_VERSION, "materials": out, "fx_usd_per_eur": inp["fx_usd_per_eur"] or cm.DEFAULT_FX_USD_PER_EUR, "live": inp["live"]}


@router.get("/procurement/products")
def products(p: Principal = Depends(get_principal)):
    p.require("events:read")
    return {"model_version": cm.MODEL_VERSION, "excluded": cm.EXCLUDED, "products": [
        {"key": x.key, "label": x.label, "unit": x.unit, "bom_t": x.bom_t, "lead_time_months": x.lead_time_months,
         "confidence": x.confidence, "notes": x.notes} for x in cm.PRODUCTS.values()]}


@router.get("/procurement/should-cost/{product_key}")
def should_cost(product_key: str, live: bool = True, lead_time_months: float | None = None, power_eur_mwh: float | None = None,
                p: Principal = Depends(get_principal)):
    p.require("events:read")
    if product_key not in cm.PRODUCTS:
        raise HTTPException(404, f"Unknown product. Known: {', '.join(cm.PRODUCTS)}")
    inp = _inputs(live)
    r = cm.should_cost(product_key, prices=inp["prices"], fx_usd_per_eur=inp["fx_usd_per_eur"], power_eur_mwh=power_eur_mwh, lead_time_months=lead_time_months)
    r["live"] = inp["live"]
    return r


@router.get("/procurement/benchmarks")
def benchmarks(live: bool = True, p: Principal = Depends(get_principal)):
    p.require("events:read")
    inp = _inputs(live)
    return {"model_version": cm.MODEL_VERSION, "note": cm.BENCHMARK_NOTE,
            "checks": [cm.benchmark_check(k, prices=inp["prices"], fx_usd_per_eur=inp["fx_usd_per_eur"]) for k in cm.BENCHMARKS]}


class SensitivityBody(BaseModel):
    shocks_pct: dict[str, float] = Field(..., description="material key -> % change, e.g. {'copper': 10}")
    lead_time_months: float | None = None
    live: bool = True


@router.post("/procurement/should-cost/{product_key}/sensitivity")
def sensitivity(product_key: str, body: SensitivityBody, p: Principal = Depends(get_principal)):
    p.require("events:read")
    if product_key not in cm.PRODUCTS:
        raise HTTPException(404, "Unknown product")
    unknown = set(body.shocks_pct) - set(cm.MATERIALS)
    if unknown:
        raise HTTPException(400, f"Unknown materials: {', '.join(sorted(unknown))}")
    inp = _inputs(body.live)
    return cm.sensitivity(product_key, body.shocks_pct, prices=inp["prices"], fx_usd_per_eur=inp["fx_usd_per_eur"], lead_time_months=body.lead_time_months)


class MetalClauseBody(BaseModel):
    base_price_eur: float
    metal_t: dict[str, float]
    base_eur_t: dict[str, float]
    current_eur_t: dict[str, float]
    loss: float = 0.0


@router.post("/procurement/metal-clause")
def metal_clause(body: MetalClauseBody, p: Principal = Depends(get_principal)):
    p.require("events:read")
    missing = (set(body.metal_t) - set(body.base_eur_t)) | (set(body.metal_t) - set(body.current_eur_t))
    if missing:
        raise HTTPException(400, f"Base and current prices needed for: {', '.join(sorted(missing))}")
    return cm.metal_clause(body.base_price_eur, body.metal_t, body.base_eur_t, body.current_eur_t, body.loss)


# --- Forecasts, scenarios and stock decisions (forecast-v1, scenario-v1, procure-rules-v1) ----------------------

def _history(live: bool) -> dict:
    return fc.load_history() if live else {"series": fc.load_history_csv(), "origin": {}, "errors": {}}


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m")


def _no_history(h: dict) -> dict | None:
    if not h["series"]:
        return {"model_version": fc.MODEL_VERSION, "status": "no_history",
                "detail": "No monthly price history reachable (FRED/ECB) and no snapshot CSV; nothing is forecast.", "errors": h["errors"]}
    return None


@router.get("/procurement/forecast/materials")
def forecast_materials(horizon: int = 36, live: bool = True, backtest: bool = False, p: Principal = Depends(get_principal)):
    p.require("events:read")
    h = _history(live)
    if (empty := _no_history(h)) is not None:
        return empty
    out = fc.material_forecast(h, horizon=max(1, min(horizon, 60)))
    if backtest:
        out["backtest"] = fc.backtest(h)
    return out


@router.get("/procurement/forecast/products/{product_key}")
def forecast_product(product_key: str, horizon: int = 36, live: bool = True, lead_time_months: float | None = None,
                     p: Principal = Depends(get_principal)):
    p.require("events:read")
    if product_key not in cm.PRODUCTS:
        raise HTTPException(404, f"Unknown product. Known: {', '.join(cm.PRODUCTS)}")
    h = _history(live)
    if (empty := _no_history(h)) is not None:
        return empty
    return fc.product_forecast(product_key, h, horizon=max(1, min(horizon, 60)), lead_time_months=lead_time_months)


@router.get("/procurement/forecast/supply-chain")
def forecast_supply_chain(years: int = 5, p: Principal = Depends(get_principal)):
    p.require("events:read")
    return fc.supply_chain_forecast(years=max(1, min(years, 10)))


@router.get("/procurement/scenarios")
def list_scenarios(p: Principal = Depends(get_principal)):
    p.require("events:read")
    return {"model_version": sc.MODEL_VERSION,
            "scenarios": [{"key": s.key, "label": s.label, "shocks_pct": s.shocks_pct, "lead_time_factor": s.lead_time_factor,
                           "tender_markup": s.tender_markup, "extra_tender_months": s.extra_tender_months,
                           "project_delay_months": s.project_delay_months, "reason": s.reason, "data_origin": s.data_origin}
                          for s in sc.SCENARIOS.values()],
            "projects": [{"key": x.key, "name": x.name, "tso": x.tso, "need_month": x.need_month, "hub": x.hub, "notes": x.notes,
                          "items": [{"product": i.product_key, "quantity": i.quantity} for i in x.items], "data_origin": x.data_origin}
                         for x in sc.PROJECTS.values()],
            "hubs": sc.HUBS}


class PlanBody(BaseModel):
    projects: list[str] | None = None
    scenarios: list[str] | None = None
    weights: dict[str, float] | None = Field(None, description="team-set scenario weights; omitted = equal, not probabilities")
    carry_rate: float | None = Field(None, ge=0, le=0.5, description="annual cost of capital tied up in stock")
    delay_cost_eur_per_month: dict[str, float] | None = None
    live: bool = True


@router.post("/procurement/plan")
def procurement_plan(body: PlanBody, p: Principal = Depends(get_principal)):
    p.require("events:read")
    unknown = set(body.projects or []) - set(sc.PROJECTS) | set(body.scenarios or []) - set(sc.SCENARIOS)
    if unknown:
        raise HTTPException(400, f"Unknown projects or scenarios: {', '.join(sorted(unknown))}")
    h = _history(body.live)
    return dec.plan(h, _now(), projects=body.projects, scenarios=body.scenarios, weights=body.weights,
                    carry_rate=body.carry_rate if body.carry_rate is not None else dec.DEFAULT_CARRY_RATE,
                    delay_cost=body.delay_cost_eur_per_month)
