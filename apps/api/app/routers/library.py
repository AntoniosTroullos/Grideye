"""Scenario library, surrogate-v1, event-type classifier, and the reference data behind the models (workstream C).

* ``/scenario-library``: precomputed PyPSA scenarios, surrogate estimates, the model cards, the classifier.
* ``/reference``: ACER unit costs, 2030 presets, land checks (Natura 2000, CORINE), map layers of the model inputs
  (Natura 2000, CORINE, NUTS 2, GEBCO bathymetry), weather (Open-Meteo forecast and ERA5 reanalysis) and stored
  load/wind/solar forecasts. Every item carries its source, licence and ``data_origin``.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.models import Event, MarketObservation, MarketSeries
from ..core.settings import get_settings
from ..reference import land, presets_2030, unit_costs
from ..scenarios import classify, library, surrogate
from ..scenarios.spec import spec_hash, validate_spec

router = APIRouter(tags=["scenario-library"])


# --------------------------------------------------------------------------- scenario library and surrogate


@router.get("/scenario-library")
def library_list(type: str | None = None, origin: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """The current library: solved scenarios (curated, event-drafted, training samples) with their headline differences."""
    p.require("scenarios:read")
    return library.entries(db, p.org_id, type_=type, origin=origin)


@router.get("/scenario-library/surrogate")
def surrogate_card(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """surrogate-v1 model card: samples, feature ranges, 5-fold holdout error per output."""
    p.require("scenarios:read")
    run = library.latest_run(db)
    if run is None or not run.surrogate_card:
        return {"version": surrogate.VERSION, "trained": False, "reason": "The nightly scenario library has not produced a trained model yet."}
    return {"trained": True, "run_id": run.id, "period": [run.period_start.isoformat() if run.period_start else None, run.period_end.isoformat() if run.period_end else None],
            **run.surrogate_card}


class SpecIn(BaseModel):
    spec: dict


def _spec(body: SpecIn):
    try:
        return validate_spec(body.spec)
    except ValidationError as e:
        raise HTTPException(422, f"Not a valid scenario spec: {e.errors()[:3]}") from e


@router.post("/scenario-library/predict")
def library_predict(body: SpecIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Precomputed PyPSA result if the library has this exact scenario, else the surrogate-v1 estimate (or the reason there is none)."""
    p.require("scenarios:read")
    sp = _spec(body)
    hit = library.lookup(db, spec_hash(sp))
    if hit:
        return hit
    return surrogate.explain(sp, db)


@router.get("/scenario-library/lookup/{spec_hash_}")
def library_lookup(spec_hash_: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    hit = library.lookup(db, spec_hash_)
    if hit is None:
        raise HTTPException(404, "Not in the current scenario library.")
    return hit


class ClassifyIn(BaseModel):
    text: str | None = Field(default=None, max_length=4000)
    event_id: int | None = None


@router.post("/scenario-library/classify")
def library_classify(body: ClassifyIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Which of the 7 scenario types fits an event or a sentence (event-type-v1)."""
    p.require("events:read")
    text = body.text
    if body.event_id is not None:
        ev = db.get(Event, body.event_id)
        if ev is None or ev.org_id != p.org_id:
            raise HTTPException(404, "Event not found.")
        text = f"{ev.title}. {ev.summary or ''}"
    if not text:
        raise HTTPException(400, "Give a text or an event.")
    return classify.predict(text)


@router.get("/scenario-library/classifier")
def classifier_card(p: Principal = Depends(get_principal)):
    p.require("scenarios:read")
    return classify.card()


# --------------------------------------------------------------------------- reference data


@router.get("/reference/unit-costs")
def ref_unit_costs(p: Principal = Depends(get_principal)):
    p.require("scenarios:read")
    return unit_costs.table()


@router.get("/reference/presets")
def ref_presets(p: Principal = Depends(get_principal)):
    p.require("scenarios:read")
    return presets_2030.overview()


@router.get("/reference/land")
def ref_land(lat: float, lon: float, p: Principal = Depends(get_principal)):
    """Natura 2000 (inside / nearest within 10 km) and CORINE land cover at a point, live from the EEA map services."""
    p.require("scenarios:read")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "Latitude/longitude out of range.")
    return land.check_site(lat, lon)


_EXPORT = "export?bbox={bbox-epsg-3857}&bboxSR=3857&imageSR=3857&size=256,256&format=png32&transparent=true&f=image"
GEBCO_WMS = ("https://wms.gebco.net/mapserv?service=WMS&request=GetMap&version=1.3.0&layers=GEBCO_LATEST&styles=&crs=EPSG:3857"
             "&bbox={bbox-epsg-3857}&width=256&height=256&format=image/png&transparent=true")
NUTS_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_20M_2024_4326_LEVL_2.geojson"
CWE_BBOX = [-5.5, 42.0, 15.5, 55.5]
LAYERS = [
    {"key": "natura2000", "label": "Natura 2000 protected sites", "kind": "raster", "url": f"{land.NATURA_SERVICE}/{_EXPORT}",
     "licence": land.NATURA_SOURCE["licence"], "source_url": land.NATURA_SOURCE["url"], "attribution": "Natura 2000 © EEA",
     "definition": "Sites protected under the EU Birds and Habitats Directives; PyPSA-Eur excludes them for solar and restricts wind. Used for the land check of new large loads."},
    {"key": "corine", "label": "CORINE land cover 2018", "kind": "raster", "url": f"{land.CORINE_SERVICE}/{_EXPORT}",
     "licence": land.CORINE_SOURCE["licence"], "source_url": land.CORINE_SOURCE["url"], "attribution": "CORINE Land Cover 2018 © Copernicus / EEA",
     "definition": "44 land-cover classes at 100 m; PyPSA-Eur's land eligibility for wind and solar starts from it."},
    {"key": "nuts2", "label": "NUTS 2 regions (2024)", "kind": "geojson", "url": "/v1/reference/layers/nuts2.geojson",
     "licence": "© EuroGeographics for the administrative boundaries; Eurostat GISCO terms (attribution required)", "source_url": "https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics",
     "attribution": "© EuroGeographics, Eurostat GISCO", "definition": "Statistical regions PyPSA-Eur uses to distribute demand and to cluster the network (here BE, NL, DE, FR, LU)."},
    {"key": "gebco", "label": "GEBCO bathymetry", "kind": "raster", "url": GEBCO_WMS,
     "licence": "GEBCO Grid: free to use with attribution (GEBCO Compilation Group)", "source_url": "https://www.gebco.net/data_and_products/gridded_bathymetry_data/",
     "attribution": "GEBCO Compilation Group (2024) GEBCO 2024 Grid", "definition": "Sea depth; PyPSA-Eur limits offshore wind by water depth (fixed foundations to about 50-60 m)."},
]


@router.get("/reference/layers")
def ref_layers(p: Principal = Depends(get_principal)):
    """Map layers of the model inputs. Rasters are tile templates served by EEA and GEBCO directly; NUTS is proxied here."""
    p.require("map:read")
    return {"layers": [ly | {"data_origin": "public_reference", "bbox": CWE_BBOX} for ly in LAYERS]}


_nuts: dict = {}


@router.get("/reference/layers/nuts2.geojson")
def ref_nuts2(p: Principal = Depends(get_principal)):
    """NUTS 2 regions of the modelled area, from Eurostat GISCO (cached for a day)."""
    p.require("map:read")
    if _nuts.get("t", 0) > time.time() - 86400:
        return _nuts["fc"]
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": get_settings().ingestion_user_agent}, follow_redirects=True) as c:
            r = c.get(NUTS_URL)
            r.raise_for_status()
            fc = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(502, f"Eurostat GISCO is unreachable ({type(e).__name__}).") from e
    keep = {"BE", "NL", "DE", "FR", "LU"}
    feats = [f for f in fc.get("features") or [] if (f.get("properties") or {}).get("CNTR_CODE") in keep]
    for f in feats:
        pr = f.get("properties") or {}
        f["properties"] = {"id": pr.get("NUTS_ID"), "name": pr.get("NAME_LATN") or pr.get("NUTS_NAME"), "country": pr.get("CNTR_CODE")}
    out = {"type": "FeatureCollection", "features": feats, "source": NUTS_URL, "data_origin": "public_reference"}
    _nuts.update(t=time.time(), fc=out)
    return out


WEATHER_VARS = {
    "wind_100m": ("wind_speed_100m", "m/s", "Wind speed at 100 m (typical hub height)"),
    "solar_ghi": ("shortwave_radiation", "W/m²", "Global horizontal irradiance (shortwave radiation)"),
    "temp_2m": ("temperature_2m", "°C", "Air temperature at 2 m"),
}
WX_POINTS = {"BE": (50.64, 4.67), "BE_OFFSHORE": (51.6, 2.9), "NL": (52.25, 5.6), "DE": (51.1, 10.2), "FR": (46.6, 2.4)}
_wx: dict = {}


@router.get("/reference/weather")
def ref_weather(zone: str = "BE", kind: str = "forecast", var: str = "wind_100m", p: Principal = Depends(get_principal)):
    """Hourly weather at the zone's reference point: Open-Meteo forecast (next 7 days) or ERA5 reanalysis (last 30 days, ~5-day lag)."""
    p.require("scenarios:read")
    zone = zone.upper()
    if zone not in WX_POINTS or kind not in ("forecast", "era5") or var not in WEATHER_VARS:
        raise HTTPException(400, f"zone in {list(WX_POINTS)}, kind in forecast|era5, var in {list(WEATHER_VARS)}")
    om_var, unit, definition = WEATHER_VARS[var]
    lat, lon = WX_POINTS[zone]
    key = (zone, kind, var)
    if key in _wx and _wx[key][0] > time.time() - 3600:
        return _wx[key][1]
    params = {"latitude": lat, "longitude": lon, "hourly": om_var, "timezone": "UTC", "wind_speed_unit": "ms"}
    if kind == "forecast":
        url, params["forecast_days"] = "https://api.open-meteo.com/v1/forecast", 7
        source = "Open-Meteo forecast API (national weather services' models), CC BY 4.0"
    else:
        end = datetime.now(UTC).date() - timedelta(days=6)
        url = "https://archive-api.open-meteo.com/v1/era5"
        params |= {"start_date": (end - timedelta(days=30)).isoformat(), "end_date": end.isoformat()}
        source = "ERA5 reanalysis (Copernicus Climate Change Service, ECMWF) via Open-Meteo, CC BY 4.0"
    base = {"zone": zone, "kind": kind, "var": var, "unit": unit, "definition": definition, "point": {"lat": lat, "lon": lon}, "source": source,
            "licence": "CC BY 4.0 (Open-Meteo); ERA5 contains modified Copernicus Climate Change Service information", "data_origin": "live" if kind == "forecast" else "public_reference"}
    try:
        with httpx.Client(timeout=15, headers={"User-Agent": get_settings().ingestion_user_agent}) as c:
            r = c.get(url, params=params)
            r.raise_for_status()
            h = r.json().get("hourly") or {}
    except (httpx.HTTPError, ValueError) as e:
        return base | {"series": [], "reason": f"Open-Meteo unreachable ({type(e).__name__})."}
    series = [{"t": f"{t}:00Z" if len(t) == 16 else t, "value": v} for t, v in zip(h.get("time") or [], h.get(om_var) or [], strict=False) if v is not None]
    out = base | {"series": series}
    _wx[key] = (time.time(), out)
    return out


@router.get("/reference/forecasts")
def ref_forecasts(zone: str = "BE", p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Stored load, wind and solar forecasts for a zone (Elia day-ahead and most recent forecasts for Belgium), last day to 4 days ahead."""
    p.require("scenarios:read")
    zone = zone.upper()
    now = datetime.now(UTC)
    rows = db.scalars(select(MarketSeries).where(MarketSeries.country == zone, MarketSeries.key.like("%.forecast") | MarketSeries.key.like("%.dayahead"))).all()
    series = []
    for s in rows:
        pts = db.execute(select(MarketObservation.observed_at, MarketObservation.value).where(MarketObservation.series_key == s.key,
                                                                                               MarketObservation.observed_at >= now - timedelta(days=1),
                                                                                               MarketObservation.observed_at <= now + timedelta(days=4))
                         .order_by(MarketObservation.observed_at)).all()
        if pts:
            series.append({"key": s.key, "label": s.label, "unit": s.unit, "definition": s.label, "source": s.attribution, "data_origin": "live",
                           "points": [{"t": t.isoformat(), "value": v} for t, v in pts]})
    out = {"zone": zone, "series": series}
    if not series:
        out["reason"] = (f"No stored forecasts for {zone} in the last day or next 4 days." if zone == "BE"
                         else f"Only Belgian forecasts (Elia) are ingested; none for {zone}.")
    return out
