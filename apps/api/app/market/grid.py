"""Live grid view: hourly production mix, carbon intensity, prices and physical flows per zone.

Inputs are stored observations only (Energy-Charts/ENTSO-E for BE, DE, NL, FR; Elexon BMRS for
GB), the same upstream families open grid maps such as Electricity Maps use. Nothing here is a
model output; the carbon figures are arithmetic on observed MW with published emission factors.

Method (``grid-carbon-v1``):

* Production intensity = sum(MW x factor) / sum(MW) over generation, storage excluded.
* Consumption intensity is a one-step import adjustment: physical imports are added to the mix
  at the exporting zone's production intensity. Imports from zones outside the map use the
  importing zone's own production intensity, and the MW affected are reported. Full flow tracing
  (as Electricity Maps does) would also follow imports of imports; this does not.
* Factors are IPCC AR5 WG3 Annex III lifecycle medians (gCO2eq/kWh). Oil and "other" have no
  AR5 median and use stated assumptions.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import MarketObservation, MarketSeries
from . import elexon, elia
from . import energy_charts as ec

VERSION = "grid-carbon-v1"
STALE_AFTER = timedelta(hours=6)

ZONES = {
    "BE": {"label": "Belgium", "lat": 50.64, "lon": 4.67, "sources": ["ENTSO-E via Energy-Charts", "Elia Open Data"]},
    "NL": {"label": "Netherlands", "lat": 52.25, "lon": 5.6, "sources": ["ENTSO-E via Energy-Charts"]},
    "DE": {"label": "Germany", "lat": 51.1, "lon": 10.2, "sources": ["ENTSO-E via Energy-Charts"]},
    "FR": {"label": "France", "lat": 46.6, "lon": 2.4, "sources": ["ENTSO-E via Energy-Charts"]},
    "GB": {"label": "Great Britain", "lat": 52.8, "lon": -1.6, "sources": ["Elexon BMRS (FUELINST)"]},
}

#: Interconnections drawn on the map; capacity is indicative nameplate in MW (same figures as the simulation).
LINKS = [
    ("BE-NL", "BE", "NL", 2400, "AC border"), ("BE-FR", "BE", "FR", 2800, "AC border"), ("BE-DE", "BE", "DE", 1000, "ALEGrO (HVDC)"),
    ("BE-GB", "BE", "GB", 1000, "Nemo Link (HVDC)"), ("DE-NL", "DE", "NL", 4000, "AC border"), ("DE-FR", "DE", "FR", 3000, "AC border"),
    ("NL-GB", "NL", "GB", 1000, "BritNed (HVDC)"), ("FR-GB", "FR", "GB", 4000, "IFA, IFA2, ElecLink (HVDC)"),
]

#: gCO2eq/kWh lifecycle, IPCC AR5 WG3 Annex III medians unless marked as an assumption.
FACTORS = {
    "nuclear": (12, "IPCC AR5"), "coal": (820, "IPCC AR5"), "gas": (490, "IPCC AR5"), "biomass": (230, "IPCC AR5"),
    "hydro": (24, "IPCC AR5"), "wind": (11, "IPCC AR5 (onshore)"), "wind_onshore": (11, "IPCC AR5"), "wind_offshore": (12, "IPCC AR5"),
    "solar": (48, "IPCC AR5 (utility PV)"), "geothermal": (38, "IPCC AR5"), "oil": (650, "assumption"), "other": (700, "assumption"),
}
LOW_CARBON = ec.RENEWABLE_GROUPS | {"nuclear"}
GROUP_ORDER = ["nuclear", "wind", "wind_offshore", "wind_onshore", "solar", "hydro", "biomass", "geothermal", "gas", "coal", "oil", "other", "storage_discharge"]


def _round(v: float | None, n: int = 0):
    return None if v is None else round(v, n) if n else round(v)


def _zone_hour(slot: dict) -> dict:
    prod = {g: v for g, v in slot["production"].items() if g != "storage_discharge" and v > 0}
    total = sum(prod.values())
    ci = sum(v * FACTORS[g][0] for g, v in prod.items()) / total if total > 0 else None
    return {
        "production": {g: _round(v) for g, v in sorted(slot["production"].items(), key=lambda kv: GROUP_ORDER.index(kv[0]) if kv[0] in GROUP_ORDER else 99) if v},
        "generation_mw": _round(total) if total else None,
        "ci_production": _round(ci),
        "renewable_pct": _round(100 * sum(v for g, v in prod.items() if g in ec.RENEWABLE_GROUPS) / total, 1) if total else None,
        "low_carbon_pct": _round(100 * sum(v for g, v in prod.items() if g in LOW_CARBON) / total, 1) if total else None,
        "load_mw": _round(slot.get("load")),
        "price": _round(slot.get("price"), 1),
        "flows": {n: _round(v) for n, v in sorted(slot["flows"].items(), key=lambda kv: -abs(kv[1]))},
        **({"tso": {k: _round(v, 1) for k, v in slot["tso"].items()}} if slot.get("tso") else {}),
    }


def _tso_check(frames: list[dict]) -> dict | None:
    """Compare this method's Belgian intensity with Elia's own published consumption-based intensity."""
    pairs = [(f["zones"]["BE"]["ci"], f["zones"]["BE"]["tso"]["co2.consumption"]) for f in frames
             if f["zones"].get("BE", {}).get("ci") is not None and not f["zones"]["BE"]["partial"] and (f["zones"]["BE"].get("tso") or {}).get("co2.consumption") is not None]
    if not pairs:
        return None
    n = len(pairs)
    return {"zone": "BE", "hours": n, "ours_avg": _round(sum(a for a, _ in pairs) / n), "elia_avg": _round(sum(b for _, b in pairs) / n),
            "mae": _round(sum(abs(a - b) for a, b in pairs) / n),
            "definition": "Mean absolute difference between this page's consumption intensity for Belgium and Elia's published consumption-based CO2 intensity (Elia Open Data ods192), over complete hours where both exist."}


def live(db: Session, hours: int = 48) -> dict:
    hours = max(6, min(hours, 24 * 7))
    series = {s.key: s for s in db.scalars(select(MarketSeries).where(MarketSeries.country.in_(ZONES)))}
    gen_last = [s.last_observed_at for s in series.values() if s.category == "generation" and s.last_observed_at]
    base = {
        "version": VERSION, "data_origin": "live", "zones": ZONES,
        "links": [{"key": k, "from": a, "to": b, "capacity_mw": c, "label": lbl, "kind": "observed"} for k, a, b, c, lbl in LINKS],
        "factors": {g: {"g_per_kwh": f, "source": src} for g, (f, src) in FACTORS.items()},
        "method": __doc__.split("Method (``grid-carbon-v1``):")[1].strip(),
        "attribution": [ec.ATTRIBUTION, elexon.ATTRIBUTION, elia.SERIES_ATTRIBUTION],
        "license_notes": sorted({s.license_note for s in series.values() if s.license_note}),
        "notes": {"GB": elexon.NOTE},
    }
    if not gen_last:
        return base | {"available": False, "hours": [], "frames": [], "default_index": None, "stale": True, "last_observed_at": None, "tso_check": None}
    anchor = max(gen_last).replace(minute=0, second=0, microsecond=0)
    since = anchor - timedelta(hours=hours - 1)
    hour = func.date_trunc("hour", MarketObservation.observed_at)
    rows = db.execute(
        select(MarketObservation.series_key, hour.label("h"), func.avg(MarketObservation.value))
        .where(MarketObservation.series_key.in_(series.keys()), MarketObservation.observed_at >= since, MarketObservation.observed_at < anchor + timedelta(hours=1))
        .group_by(MarketObservation.series_key, "h")
    ).all()
    slots: dict[datetime, dict[str, dict]] = defaultdict(lambda: defaultdict(lambda: {"production": defaultdict(float), "flows": defaultdict(float)}))
    for key, h, v in rows:
        s, v = series[key], float(v)
        slot = slots[h][s.country]
        if s.category == "generation" or s.group == "storage_discharge":
            slot["production"][s.group] += v
        elif s.category == "load":
            slot["load"] = slot.get("load", 0.0) + v
        elif s.category == "price":
            slot["price"] = v
        elif s.category == "flow":
            slot["flows"][s.group] += v
        elif s.category == "tso":
            slot.setdefault("tso", {})[s.group] = v
    times = sorted(slots)
    frames = []
    for t in times:
        zones = {z: _zone_hour(slots[t][z]) for z in ZONES if z in slots[t]}
        for z, d in zones.items():
            own = d["ci_production"]
            if own is None:
                d["ci"], d["imports_assumed_mw"] = None, 0
                continue
            mass, energy, assumed = own * (d["generation_mw"] or 0), float(d["generation_mw"] or 0), 0.0
            for n, mw in d["flows"].items():
                if mw <= 0:
                    continue
                other = zones.get(n, {}).get("ci_production")
                if other is None:
                    other, assumed = own, assumed + mw
                mass, energy = mass + mw * other, energy + mw
            d["ci"] = _round(mass / energy) if energy else own
            d["imports_assumed_mw"] = _round(assumed)
            d["imports_mw"] = _round(sum(v for v in d["flows"].values() if v > 0))
            d["exports_mw"] = _round(-sum(v for v in d["flows"].values() if v < 0))
        flows: dict[str, float] = {}
        for key, a, b, _cap, _ in LINKS:
            # Each zone reports imports (+) per neighbour; a->b is b's import from a, or minus a's import from b.
            fa, fb = slots[t][a]["flows"] if a in slots[t] else {}, slots[t][b]["flows"] if b in slots[t] else {}
            if a in fb or b in fa:
                flows[key] = _round(fb[a] if a in fb else -fa[b])
        frames.append({"t": t.isoformat(), "zones": zones, "flows": flows})
    # The newest hours are often partial (some fuels not yet reported). A zone-hour whose generation is
    # under 70 % of the zone's median in the window is flagged, and the default hour is the latest one
    # where the most zones are complete.
    for z in ZONES:
        gens = sorted(f["zones"][z]["generation_mw"] for f in frames if z in f["zones"] and f["zones"][z]["generation_mw"])
        median = gens[len(gens) // 2] if gens else 0
        for f in frames:
            d = f["zones"].get(z)
            if d is not None:
                d["partial"] = d["ci"] is None or (d["generation_mw"] or 0) < 0.7 * median

    def complete(f: dict) -> int:
        return sum(1 for d in f["zones"].values() if not d["partial"])

    best = max((complete(f) for f in frames), default=0)
    default_index = max((i for i, f in enumerate(frames) if complete(f) == best), default=None) if best else None
    last = max(gen_last)
    return base | {"available": True, "hours": [f["t"] for f in frames], "frames": frames, "default_index": default_index, "tso_check": _tso_check(frames),
                   "last_observed_at": last.isoformat(), "stale": utcnow() - last > STALE_AFTER}


def context(db: Session, zone: str = "BE") -> dict:
    """What surrounds the grid hour by hour: weather forecast for the zone, Core flow-based congestion and Belgian gas flows."""
    from . import feeds

    now = utcnow()
    zone = zone.upper()
    points = [k for k, v in feeds.WX_POINTS.items() if v[0] == zone]

    def rows(keys: list[str], start, end) -> dict[str, list]:
        got = db.execute(select(MarketObservation.series_key, MarketObservation.observed_at, MarketObservation.value)
                         .where(MarketObservation.series_key.in_(keys), MarketObservation.observed_at >= start, MarketObservation.observed_at < end)
                         .order_by(MarketObservation.observed_at)).all()
        out: dict[str, list] = defaultdict(list)
        for k, t, v in got:
            out[k].append((t, v))
        return out

    wx_keys = [f"wx.{p}.{s}" for p in points for s in ("wind100", "solar_radiation", "temperature")]
    wx = rows(wx_keys, now - timedelta(hours=24), now + timedelta(hours=96))
    hours = sorted({t for v in wx.values() for t, _ in v})
    lookup = {k: dict(v) for k, v in wx.items()}
    weather = [{"t": t.isoformat(), **{f"{p}.{s}": lookup.get(f"wx.{p}.{s}", {}).get(t) for p in points for s in ("wind100", "solar_radiation", "temperature")}} for t in hours]
    jao = rows(["be.jao.binding_cnecs", "be.jao.binding_cnecs_elia", "be.jao.max_shadow_price", "be.jao.min_net_pos", "be.jao.max_net_pos"], now - timedelta(days=3), now + timedelta(days=2))
    jt = sorted({t for v in jao.values() for t, _ in v})
    jl = {k: dict(v) for k, v in jao.items()}
    congestion = [{"t": t.isoformat(), **{k.split(".")[-1]: jl.get(k, {}).get(t) for k in jl}} for t in jt]
    gas = rows(["be.gas.entry", "be.gas.exit", "be.gas.lng_zeebrugge"], now - timedelta(days=14), now + timedelta(days=1))
    gt = sorted({t for v in gas.values() for t, _ in v})
    gl = {k: dict(v) for k, v in gas.items()}
    gas_days = [{"t": t.isoformat(), **{k.split(".")[-1]: gl.get(k, {}).get(t) for k in gl}} for t in gt]
    labels = {p: feeds.WX_POINTS[p][1] for p in points}
    return {"zone": zone, "now": now.isoformat(), "points": labels, "weather": weather, "congestion": congestion, "gas": gas_days, "feeds": feeds.status(db),
            "attribution": [feeds.WX_ATTRIBUTION, feeds.JAO_ATTRIBUTION, feeds.ENTSOG_ATTRIBUTION],
            "definitions": {"wind100": "Forecast wind speed at 100 m (typical hub height), km/h.", "solar_radiation": "Forecast shortwave solar radiation, W/m².",
                            "binding_cnecs": "Flow-based constraints (critical network elements) that limited the Core day-ahead market in that hour; 'Elia' = elements operated by Elia.",
                            "max_shadow_price": "Highest shadow price among that hour's binding constraints (EUR/MW): what one more MW of capacity on it was worth to the market.",
                            "gas": "Physical gas flow into (entry) and out of (exit) the Belgian Fluxys network per gas day, GWh/d; LNG = send-out at Zeebrugge."}}
