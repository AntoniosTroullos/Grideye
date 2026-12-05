"""Raw material -> factory -> price Elia pays (cost-v1). Deterministic; no LLM produces these numbers.

Model (see docs/DATA_MODEL.md, "Procurement cost model"):

    mass_k [t/km]  = n * A[mm2] * rho_k[g/cm3] * k_lay / 1000
    C_t            = sum_i q_i (1 + loss_i) p_i,t / FX_t   (metals priced in USD/t)
                   + E * p_el + conversion
    P_Elia,t       = C_t * (1 + m0 + kappa * max(0, LT_t/LT_0 - 1))      (transport added by logistics)

The elasticity of P to one material is its share of C (margin scales the whole cost), so
``+10 % copper`` moves the price by ``10 % * share_copper``. Every bill-of-materials figure is an
engineering estimate from conductor physics and typical designs, labelled ``assumption``; it is not
a supplier quote. Prices carry their own ``data_origin``: ``live`` when fetched on this run,
``public_reference`` for a dated public figure, ``assumption`` where no free price exists (GOES, XLPE).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

MODEL_VERSION = "cost-v1"

DENSITY_G_CM3 = {"copper": 8.96, "aluminium": 2.70, "lead": 11.34, "steel": 7.85}
LAY_FACTOR = 1.02  # stranding/lay length adds ~2 % metal per metre of cable


@dataclass(frozen=True)
class Material:
    key: str
    label: str
    price: float  # per tonne, in ``currency``
    currency: str  # "USD" (exchange-traded metals) or "EUR"
    data_origin: str
    source: str
    as_of: str
    fred_series: str | None = None  # monthly IMF series on FRED that replaces the snapshot when live


# Fallback snapshot. Live values (FRED/IMF monthly averages of LME prices) replace the metals on refresh.
MATERIALS: dict[str, Material] = {m.key: m for m in [
    Material("copper", "Copper, LME grade A", 14474, "USD", "public_reference", "World Bank Pink Sheet monthly average (secondary copy), Sep 2026", "2026-09", "PCOPPUSDM"),
    Material("aluminium", "Aluminium, LME 99.7 %", 3161, "USD", "public_reference", "World Bank Pink Sheet monthly average (secondary copy), Jul 2026", "2026-07", "PALUMUSDM"),
    Material("lead", "Lead, LME", 1842, "USD", "public_reference", "World Bank Pink Sheet monthly average (secondary copy), Jul 2026", "2026-07", "PLEADUSDM"),
    Material("zinc", "Zinc, LME (galvanising)", 2900, "USD", "assumption", "Approximate level; replaced by FRED PZINCUSDM when live", "2026", "PZINCUSDM"),
    Material("steel", "Structural / armour steel", 750, "EUR", "assumption", "Approximate EU hot-rolled level; track with Eurostat PPI C24.10", "2026"),
    Material("goes", "Grain-oriented electrical steel (GOES)", 3500, "EUR", "assumption", "No public price; proxy = Comext HS 7225.11 import unit value", "2026"),
    Material("xlpe", "XLPE / semiconductive compound", 2500, "EUR", "assumption", "No public price; track with BLS WPU0662 / Eurostat PPI C20.16", "2026"),
    Material("pe", "PE jacket compound", 1700, "EUR", "assumption", "Approximate; track with BLS WPU0662", "2026"),
    Material("oil", "Transformer mineral oil", 1800, "EUR", "assumption", "Approximate; moves with Brent (FRED POILBREUSDM)", "2026"),
    Material("paper", "Insulation paper and pressboard", 4000, "EUR", "assumption", "Approximate", "2026"),
    Material("sf6", "SF6 / insulating gas", 20000, "EUR", "assumption", "Approximate", "2026"),
]}

DEFAULT_FX_USD_PER_EUR = 1.15  # replaced by the ECB reference rate when live
DEFAULT_POWER_EUR_MWH = 90.0  # replaced by the Belgian day-ahead average when supplied


def conductor_mass_t_per_km(area_mm2: float, material: str, conductors: int = 1, lay_factor: float = LAY_FACTOR) -> float:
    """Metal in a stranded conductor, tonnes per km of route: n * A * rho * k_lay / 1000."""
    return conductors * area_mm2 * DENSITY_G_CM3[material] * lay_factor / 1000


@dataclass(frozen=True)
class Product:
    key: str
    label: str
    unit: str
    bom_t: dict[str, float]  # tonnes of each material per unit (before losses)
    loss: dict[str, float]  # scrap / yield loss per material
    conversion_eur: float  # labour, overheads, testing, depreciation per unit (assumption)
    energy_mwh: float  # factory electricity per unit (assumption)
    margin: float  # base margin m0 at normal lead time
    kappa: float  # margin uplift per 100 % lead-time stretch (scarcity premium)
    lead_time_months: float  # normal lead time LT_0
    notes: str
    confidence: str  # "medium" or "low"
    current_lead_time_months: float | None = None  # today's quoted lead time (public_reference), default for LT_t
    lead_time_source: str | None = None


def _cable(area: float, metal: str, *, phases: int, screen_cu: float, xlpe: float, sheath: tuple[str, float], jacket: float, armour: float = 0.0) -> dict[str, float]:
    bom = {metal: round(conductor_mass_t_per_km(area, metal, phases), 2)}
    bom["copper"] = round(bom.get("copper", 0) + phases * screen_cu, 2)
    bom["xlpe"] = phases * xlpe
    bom[sheath[0]] = round(bom.get(sheath[0], 0) + phases * sheath[1], 2)
    bom["pe"] = phases * jacket
    if armour:
        bom["steel"] = phases * armour
    return {k: v for k, v in bom.items() if v}


PRODUCTS: dict[str, Product] = {p.key: p for p in [
    Product(
        "cable_220kv_cu2500_land", "Land cable 220 kV XLPE, Cu 2,500 mm2 (3 phases)", "circuit-km",
        _cable(2500, "copper", phases=3, screen_cu=1.8, xlpe=6.6, sheath=("aluminium", 1.5), jacket=1.4),
        {"copper": 0.02, "aluminium": 0.03, "xlpe": 0.08, "pe": 0.05}, 360_000, 100, 0.12, 0.3, 18,
        "Insulation ~22 mm; Al laminated sheath; Cu wire screen. Conversion ~120 EUR/m per phase.", "medium"),
    Product(
        "cable_150kv_al1600_land", "Land cable 150 kV XLPE, Al 1,600 mm2 (3 phases)", "circuit-km",
        _cable(1600, "aluminium", phases=3, screen_cu=1.5, xlpe=4.3, sheath=("aluminium", 1.2), jacket=1.1),
        {"copper": 0.02, "aluminium": 0.03, "xlpe": 0.08, "pe": 0.05}, 240_000, 70, 0.12, 0.3, 15,
        "Typical Elia 150 kV design with aluminium conductor; metals are a small share.", "medium"),
    Product(
        "cable_525kv_hvdc_cu2500_sub", "Submarine HVDC cable 525 kV XLPE, Cu 2,500 mm2 (one pole)", "cable-km",
        _cable(2500, "copper", phases=1, screen_cu=0.0, xlpe=10.0, sheath=("lead", 15.0), jacket=3.0, armour=20.0),
        {"copper": 0.02, "lead": 0.03, "xlpe": 0.08, "pe": 0.05, "steel": 0.03}, 254_000, 160, 0.15, 0.6, 24,
        "Lead sheath and steel-wire armour; 3-4 qualified makers, capacity dominates the price. Conversion calibrated so that "
        "2023 prices and a 36-month lead time give 70 % (supply share, assumption) of Prysmian's Lot2 award (~1.1 MEUR per cable-km).", "low",
        42, "Trade analysis May 2026: 36-48 months for new 525 kV orders (market research PDF, 2026-12)"),
    Product(
        "ohl_conductor_acsr_zebra", "Overhead conductor ACSR Zebra 490/64 (one conductor)", "conductor-km",
        {"aluminium": round(conductor_mass_t_per_km(428.9, "aluminium"), 3), "steel": round(conductor_mass_t_per_km(55.6, "steel"), 3), "zinc": 0.01},
        {"aluminium": 0.02, "steel": 0.02}, 1_800, 1.5, 0.10, 0.2, 9,
        "Mass 1.62 t/km. A 380 kV double circuit with triple bundles uses 18 conductor-km per route-km.", "medium"),
    Product(
        "ohl_tower_380kv_lattice", "Lattice tower 380 kV double circuit (one tower)", "tower",
        {"steel": 45.0, "zinc": 2.5}, {"steel": 0.06}, 45_000, 20, 0.10, 0.2, 12,
        "~3 towers per route-km; hot-dip galvanised S355; foundations and erection excluded.", "medium"),
    Product(
        "power_transformer_400mva", "Power transformer 400 MVA 380/150 kV", "unit",
        {"goes": 115.0, "copper": 38.0, "steel": 55.0, "oil": 85.0, "paper": 9.0},
        {"goes": 0.08, "copper": 0.05, "steel": 0.05}, 3_260_000, 300, 0.12, 0.215, 12,
        "Core GOES, CTC copper windings, tank steel, oil. Conversion and kappa calibrated on two facts: ACER UIC 2026 average "
        "6.43 MEUR for a 400/220 kV transformer at today's prices and lead time, and +77 % price since 2019 (Wood Mackenzie) "
        "with 2019 prices, a 12-month lead time and conversion 25 % lower in 2019.", "medium",
        30, "Wood Mackenzie Q2 2025 survey: 128 weeks (market research PDF, 2026-12)"),
    Product(
        "gis_bay_380kv", "GIS bay 380 kV (one bay)", "bay",
        {"aluminium": 6.0, "copper": 1.5, "steel": 12.0, "sf6": 0.4},
        {"aluminium": 0.05}, 1_400_000, 40, 0.15, 0.25, 18,
        "Engineering and assembly dominate; metals explain little of the price.", "low",
        27, "About 2-2.5 years for HV GIS/breakers (market research PDF, 2026-12)"),
]}

EXCLUDED = {
    "hvdc_converter_station": "Priced by converter capacity of 3-4 suppliers and slot reservations, not by materials. Track with lead times and award prices (tenders thread).",
}


def _eur_per_t(m: Material, price: float, fx_usd_per_eur: float) -> float:
    return price / fx_usd_per_eur if m.currency == "USD" else price


def should_cost(product_key: str, prices: dict[str, dict] | None = None, fx_usd_per_eur: float | None = None,
                power_eur_mwh: float | None = None, lead_time_months: float | None = None, conversion_scale: float = 1.0) -> dict:
    """Bottom-up cost and expected price for one unit of ``product_key``.

    ``prices`` maps material key -> {"price", "currency"?, "data_origin", "source", "as_of"} and overrides the snapshot.
    ``conversion_scale`` rescales factory conversion cost (e.g. 0.8 for 2019 labour levels when back-testing).
    """
    if product_key not in PRODUCTS:
        raise KeyError(product_key)
    p = PRODUCTS[product_key]
    prices = prices or {}
    fx = fx_usd_per_eur or DEFAULT_FX_USD_PER_EUR
    power = power_eur_mwh if power_eur_mwh is not None else DEFAULT_POWER_EUR_MWH
    lt = lead_time_months if lead_time_months is not None else (p.current_lead_time_months or p.lead_time_months)

    lines = []
    for key, qty in p.bom_t.items():
        m = MATERIALS[key]
        quote = prices.get(key, {})
        raw = float(quote.get("price", m.price))
        eur_t = _eur_per_t(m, raw, fx)
        tonnes = qty * (1 + p.loss.get(key, 0.0))
        lines.append({
            "component": key, "label": m.label, "tonnes": round(tonnes, 3), "price_eur_per_t": round(eur_t, 1),
            "cost_eur": tonnes * eur_t, "data_origin": quote.get("data_origin", m.data_origin),
            "source": quote.get("source", m.source), "as_of": quote.get("as_of", m.as_of),
        })
    lines.append({"component": "energy", "label": "Factory electricity", "mwh": p.energy_mwh, "price_eur_per_mwh": power,
                  "cost_eur": p.energy_mwh * power, "data_origin": "assumption" if power_eur_mwh is None else "live",
                  "source": "Energy-Charts day-ahead average" if power_eur_mwh is not None else "Default level", "as_of": None})
    lines.append({"component": "conversion", "label": "Labour, overheads, testing, depreciation", "cost_eur": p.conversion_eur * conversion_scale,
                  "data_origin": "assumption", "source": "Engineering estimate, calibrate on awards", "as_of": None})

    cost = sum(line["cost_eur"] for line in lines)
    stretch = max(0.0, lt / p.lead_time_months - 1)
    margin = p.margin + p.kappa * stretch
    price = cost * (1 + margin)
    for line in lines:
        line["share_of_cost"] = round(line["cost_eur"] / cost, 4)
        line["cost_eur"] = round(line["cost_eur"])

    materials = [ln for ln in lines if ln["component"] in MATERIALS]
    elasticities = {ln["component"]: ln["share_of_cost"] for ln in materials}
    top = max(materials, key=lambda ln: ln["share_of_cost"])
    return {
        "model_version": MODEL_VERSION,
        "product": {"key": p.key, "label": p.label, "unit": p.unit, "confidence": p.confidence, "notes": p.notes},
        "fx_usd_per_eur": fx,
        "lines": lines,
        "cost_eur": round(cost),
        "margin": {"value": round(margin, 4), "reason": f"base {p.margin:.0%} + {p.kappa:.3g} x lead-time stretch {stretch:.0%} ({lt:g} vs normal {p.lead_time_months:g} months)",
                   "lead_time_source": p.lead_time_source if lead_time_months is None and p.current_lead_time_months else "caller"},
        "price_eur": round(price),
        "materials_share": {"value": round(sum(elasticities.values()), 4), "reason": "share of factory cost that moves with raw-material prices"},
        "elasticity": {k: {"value": v, "reason": f"+10 % {k} -> {10 * v:+.1f} % on the price (share of cost)"} for k, v in elasticities.items()},
        "main_driver": {"value": top["component"], "reason": f"{top['label']} is {top['share_of_cost']:.0%} of cost"},
        "data_origin": "synthetic" if all(ln["data_origin"] != "live" for ln in materials) else "live",
        "excludes": ["transport and insurance (logistics model)", "installation, civil works, joints and terminations", "taxes and duties"],
    }


# --- Benchmarks: installed-cost references used to check the model (public_reference) ---------------------------

ACER = "ACER Unit Investment Cost indicators, 24 April 2026 (via market research PDF, 2026-12)"
BENCHMARKS: dict[str, dict] = {
    "cable_220kv_cu2500_land": {"label": "Underground 220 kV, 1 circuit", "unit": "EUR/km", "avg": 1.91e6, "p25": 1.03e6, "p75": 2.40e6, "n": 20,
                                "source": ACER, "supply_share": (0.25, 0.5), "components": {"cable_220kv_cu2500_land": 1}},
    "cable_150kv_al1600_land": {"label": "Underground 110-150 kV, 1 circuit", "unit": "EUR/km", "avg": 1.15e6, "p25": 0.56e6, "p75": 1.59e6, "n": 20,
                                "source": ACER, "supply_share": (0.25, 0.5), "components": {"cable_150kv_al1600_land": 1}},
    "ohl_380kv_double_circuit": {"label": "OHL 400 kV, 2 circuits (18 conductor-km + 3 towers per route-km)", "unit": "EUR/km", "avg": 1.46e6, "p25": 0.58e6, "p75": 2.01e6, "n": 59,
                                 "source": ACER, "supply_share": (0.2, 0.45), "components": {"ohl_conductor_acsr_zebra": 18, "ohl_tower_380kv_lattice": 3}},
    "power_transformer_400mva": {"label": "Transformer 400/220 kV", "unit": "EUR/asset", "avg": 6.43e6, "p25": 4.86e6, "p75": 8.11e6, "n": 6,
                                 "source": ACER, "supply_share": (0.8, 1.0), "components": {"power_transformer_400mva": 1}},
    "cable_525kv_hvdc_cu2500_sub": {"label": "Prysmian Lot2 award, ~1,000 km 525 kV (2023, supply + install)", "unit": "EUR/cable-km", "avg": 1.1e6, "p25": None, "p75": None, "n": 1,
                                    "source": "50Hertz/Prysmian Lot2 (via market research PDF, 2026-12)", "supply_share": (0.6, 0.8), "components": {"cable_525kv_hvdc_cu2500_sub": 1}},
}
BENCHMARK_NOTE = ("Benchmarks are installed costs of commissioned projects or award headlines; the model prices factory supply only. "
                  "ACER: installation and civil works are half to three quarters of total cost. Supply-share ranges are assumptions.")


def benchmark_check(key: str, **kw) -> dict:
    """Model supply price vs an installed-cost benchmark: implied supply share and whether it sits in the expected range."""
    b = BENCHMARKS[key]
    supply = sum(n * should_cost(pk, **kw)["price_eur"] for pk, n in b["components"].items())
    share = supply / b["avg"]
    lo, hi = b["supply_share"]
    verdict = "consistent" if lo <= share <= hi else ("model high" if share > hi else "model low")
    return {"model_version": MODEL_VERSION, "key": key, "benchmark": {k: b[k] for k in ("label", "unit", "avg", "p25", "p75", "n", "source")},
            "model_supply_eur": round(supply), "implied_supply_share": {"value": round(share, 3), "reason": f"model supply / benchmark average; expected {lo:.0%}-{hi:.0%}"},
            "verdict": verdict, "note": BENCHMARK_NOTE}


def sensitivity(product_key: str, shocks_pct: dict[str, float], **kw) -> dict:
    """Price change for given % moves in material prices, computed exactly (not linearised)."""
    base = should_cost(product_key, **kw)
    prices = dict(kw.pop("prices", None) or {})
    for key, pct in shocks_pct.items():
        m = MATERIALS[key]
        cur = float(prices.get(key, {}).get("price", m.price))
        prices[key] = {**prices.get(key, {}), "price": cur * (1 + pct / 100)}
    shocked = should_cost(product_key, prices=prices, **kw)
    change = shocked["price_eur"] / base["price_eur"] - 1
    return {"model_version": MODEL_VERSION, "product": product_key, "shocks_pct": shocks_pct, "base_price_eur": base["price_eur"],
            "shocked_price_eur": shocked["price_eur"], "change_pct": {"value": round(100 * change, 2), "reason": "full recomputation of the bill of materials"}}


def metal_clause(base_price_eur: float, metal_t: dict[str, float], base_eur_t: dict[str, float], current_eur_t: dict[str, float], loss: float = 0.0) -> dict:
    """Cable-industry metal price adjustment: P = P0 + sum_k w_k (1+loss) (p_k,t-1 avg - p_k,0)."""
    adj = {k: w * (1 + loss) * (current_eur_t[k] - base_eur_t[k]) for k, w in metal_t.items()}
    return {"model_version": MODEL_VERSION, "base_price_eur": base_price_eur, "adjustment_eur": {k: round(v) for k, v in adj.items()},
            "price_eur": round(base_price_eur + sum(adj.values()))}


def index_clause(base_price_eur: float, fixed_share: float, weights: dict[str, float], index_base: dict[str, float], index_now: dict[str, float]) -> dict:
    """Escalation formula P = P0 (a + sum_j b_j I_j,t / I_j,0) with a + sum b = 1."""
    total = fixed_share + sum(weights.values())
    if not math.isclose(total, 1.0, abs_tol=1e-6):
        raise ValueError(f"fixed share plus weights must be 1, got {total:.4f}")
    factor = fixed_share + sum(b * index_now[j] / index_base[j] for j, b in weights.items())
    return {"model_version": MODEL_VERSION, "factor": round(factor, 5), "price_eur": round(base_price_eur * factor)}


def estimate_pass_through(ppi: list[float], drivers: dict[str, list[float]], lags: int = 2) -> dict:
    """Error-correction model on monthly logs:

    dlnP_t = a + sum_l b_l dlnX_t-l + g (lnP_t-1 - sum th_k lnX_k,t-1) + e

    Estimated in one OLS step (Bewley form); long-run pass-through th_k = -coef(lnX_k,t-1) / g.
    """
    import numpy as np

    y = np.log(np.asarray(ppi, dtype=float))
    xs = {k: np.log(np.asarray(v, dtype=float)) for k, v in drivers.items()}
    n = len(y)
    if any(len(v) != n for v in xs.values()) or n < 24 + lags:
        raise ValueError("need aligned series of at least 24 + lags months")
    start = lags + 1
    cols, names = [np.ones(n - start)], ["const"]
    for k, x in xs.items():
        dx = np.diff(x)
        for lag in range(lags + 1):
            cols.append(dx[start - 1 - lag: n - 1 - lag])
            names.append(f"d_{k}_l{lag}")
    cols.append(y[start - 1: n - 1])
    names.append("lnP_l1")
    for k, x in xs.items():
        cols.append(x[start - 1: n - 1])
        names.append(f"ln_{k}_l1")
    X = np.column_stack(cols)
    dy = np.diff(y)[start - 1:]
    coef, *_ = np.linalg.lstsq(X, dy, rcond=None)
    resid = dy - X @ coef
    r2 = 1 - resid.var() / dy.var() if dy.var() > 0 else 0.0
    c = dict(zip(names, coef))
    gamma = c["lnP_l1"]
    long_run = {k: (-c[f"ln_{k}_l1"] / gamma if gamma else float("nan")) for k in xs}
    half_life = math.log(0.5) / math.log(1 + gamma) if -1 < gamma < 0 else None
    return {
        "model_version": MODEL_VERSION, "n_months": int(len(dy)), "r2": round(float(r2), 3),
        "long_run_pass_through": {k: {"value": round(float(v), 3), "reason": f"+10 % {k} -> {10 * v:+.1f} % on the index in the long run"} for k, v in long_run.items()},
        "adjustment_speed": {"value": round(float(gamma), 3), "reason": "share of the gap to the long-run level closed each month"},
        "half_life_months": round(half_life, 1) if half_life else None,
        "short_run": {k: round(float(v), 3) for k, v in c.items() if k.startswith("d_")},
    }


# --- Live prices (free, keyless): FRED CSV for IMF monthly metal averages, ECB for EUR/USD -----------------

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
ECB_EURUSD = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=5&format=csvdata"
_CACHE: dict[str, tuple[float, object]] = {}
CACHE_SECONDS = 6 * 3600


def parse_fred_csv(text: str) -> list[tuple[str, float]]:
    out = []
    for line in text.strip().splitlines()[1:]:
        parts = line.split(",")
        if len(parts) == 2 and parts[1] not in (".", ""):
            try:
                out.append((parts[0], float(parts[1])))
            except ValueError:
                continue
    return out


def parse_ecb_csv(text: str) -> tuple[str, float] | None:
    lines = text.strip().splitlines()
    if len(lines) < 2:
        return None
    header = lines[0].split(",")
    try:
        i_t, i_v = header.index("TIME_PERIOD"), header.index("OBS_VALUE")
    except ValueError:
        return None
    last = None
    for line in lines[1:]:
        row = line.split(",")
        if len(row) > max(i_t, i_v) and row[i_v]:
            last = (row[i_t], float(row[i_v]))
    return last


def live_prices(fetch=None) -> dict:
    """Latest free prices; any source that fails keeps the snapshot value and says so."""
    cached = _CACHE.get("live")
    if cached and time.time() - cached[0] < CACHE_SECONDS and fetch is None:
        return cached[1]  # type: ignore[return-value]
    if fetch is None:
        import httpx

        def fetch(url: str) -> str:
            r = httpx.get(url, timeout=15, follow_redirects=True)
            r.raise_for_status()
            return r.text

    prices, errors = {}, {}
    for m in MATERIALS.values():
        if not m.fred_series:
            continue
        try:
            obs = parse_fred_csv(fetch(FRED_CSV.format(series=m.fred_series)))
            if obs:
                date, value = obs[-1]
                prices[m.key] = {"price": value, "currency": "USD", "data_origin": "live", "as_of": date[:7],
                                 "source": f"IMF Primary Commodity Prices via FRED {m.fred_series} (monthly average)"}
        except Exception as e:  # noqa: BLE001 - one failed series must not hide the others
            errors[m.key] = str(e)[:120]
    fx = None
    try:
        fx_obs = parse_ecb_csv(fetch(ECB_EURUSD))
        fx = {"value": fx_obs[1], "as_of": fx_obs[0], "data_origin": "live", "source": "ECB euro reference rate"} if fx_obs else None
    except Exception as e:  # noqa: BLE001
        errors["fx"] = str(e)[:120]
    result = {"prices": prices, "fx": fx, "errors": errors}
    _CACHE["live"] = (time.time(), result)
    return result
