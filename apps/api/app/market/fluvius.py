"""Fluvius open data (opendata.fluvius.be, Opendatasoft): distributed energy resources on the Flemish distribution grid.

Fluvius publishes no congestion dataset (its congestion map is a separate web page), so this reads the datasets that
show where the distribution grid is filling up: batteries, local generation per technology and private EV chargers.
Dataset ids and field names as recorded from the live catalog on 2026-12-05 (``fluvius-catalog`` ingest run).
The user approved reading the API on 2026-12-05 although the portal's default robots.txt lists /api/ for crawlers.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime

from ..core.settings import get_settings
from .energy_charts import Parsed, Point, SeriesDef

BASE_URL = "https://opendata.fluvius.be/api/explore/v2.1"
ATTRIBUTION = "Fluvius open data (opendata.fluvius.be)"
LICENSE_NOTE = "Open data license - FLUVIUS, as stated in each dataset's metadata"

STORAGE = "1_22-energieopslagsystemen-gekoppeld-op-distributienet"
LOCAL_PRODUCTION = "1_33-lp-open-data-fluvius"
EV_CHARGERS = "1_21-aangemelde-oplaadpunten-voor-ev"

QUERIES = {
    "storage": (STORAGE, {"select": "maand_in_dienst, sum(capaciteit_kwh) as kwh, sum(geinstalleerd_productievermogen_kva) as kva, count(*) as n", "group_by": "maand_in_dienst"}),
    "local_production": (LOCAL_PRODUCTION, {"select": "peildatum, technologie, sum(geinstalleerdvermogen_kva) as kva, sum(aantalinstallaties) as n", "group_by": "peildatum, technologie"}),
    "ev": (EV_CHARGERS, {"select": "jaartal_indienstname, sum(vermogen_kva) as kva, count(*) as n", "group_by": "jaartal_indienstname"}),
}


def fetch() -> dict:
    import httpx

    out = {}
    with httpx.Client(timeout=25, headers={"User-Agent": get_settings().ingestion_user_agent}) as c:
        for key, (ds, params) in QUERIES.items():
            r = c.get(f"{BASE_URL}/catalog/datasets/{ds}/exports/json", params=params)
            r.raise_for_status()
            out[key] = r.json()
    return out


def _day(v) -> datetime | None:
    if v in (None, ""):
        return None
    s = str(v)
    try:
        if len(s) == 4 and s.isdigit():
            return datetime(int(s), 1, 1, tzinfo=UTC)
        d = date.fromisoformat(s[:10])
        return datetime(d.year, d.month, d.day, tzinfo=UTC)
    except ValueError:
        return None


def _sd(key: str, label: str, unit: str, group: str) -> SeriesDef:
    return SeriesDef(key, "BE", f"fluvius:{key}", label, "der", group, unit, "fluvius", ATTRIBUTION)


def _cumulative(rows: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    total, out = 0.0, []
    for t, v in sorted(rows):
        total += v
        out.append((t, total))
    return out


def parse(payload: dict) -> Parsed:
    pts: list[Point] = []
    series: list[SeriesDef] = []
    skipped: list[str] = []

    # Batteries: monthly commissioning, shown as the running total in service (MWh, MVA, count).
    rows = [(t, r) for r in payload.get("storage") or [] if (t := _day(r.get("maand_in_dienst")))]
    if rows:
        for field, key, label, unit, scale in (("kwh", "be.fluvius.storage.energy", "Batteries on the Fluvius grid, storage capacity in service", "MWh", 1e-3),
                                               ("kva", "be.fluvius.storage.power", "Batteries on the Fluvius grid, power in service", "MVA", 1e-3),
                                               ("n", "be.fluvius.storage.count", "Batteries on the Fluvius grid, systems in service", "systems", 1.0)):
            sd = _sd(key, label, unit, "storage")
            series.append(sd)
            pts += [Point(sd, t, round(v, 2), 43200) for t, v in _cumulative([(t, float(r.get(field) or 0) * scale) for t, r in rows])]
    else:
        skipped.append("storage: no rows")

    # Local generation per technology at each reference date (already a stock, not additions).
    lp: dict[tuple[str, datetime], float] = defaultdict(float)
    for r in payload.get("local_production") or []:
        t = _day(r.get("peildatum"))
        tech = str(r.get("technologie") or "other").strip().lower() or "other"
        if t and r.get("kva") is not None:
            lp[(tech, t)] += float(r["kva"]) * 1e-3
    techs = sorted({k for k, _ in lp})
    for tech in techs:
        slug = "".join(ch if ch.isalnum() else "_" for ch in tech).strip("_")
        sd = _sd(f"be.fluvius.local_production.{slug}", f"Local generation on the Fluvius grid: {tech}", "MVA", "local_production")
        series.append(sd)
        pts += [Point(sd, t, round(v, 2), 1440) for (k, t), v in sorted(lp.items(), key=lambda kv: kv[0][1]) if k == tech]
    if lp:
        tot: dict[datetime, float] = defaultdict(float)
        for (_, t), v in lp.items():
            tot[t] += v
        sd = _sd("be.fluvius.local_production.total", "Local generation on the Fluvius grid, all technologies", "MVA", "local_production")
        series.append(sd)
        pts += [Point(sd, t, round(v, 2), 1440) for t, v in sorted(tot.items())]
    else:
        skipped.append("local_production: no rows")

    # Private EV chargers: yearly registrations, shown as the running total.
    rows = [(t, r) for r in payload.get("ev") or [] if (t := _day(r.get("jaartal_indienstname")))]
    if rows:
        for field, key, label, unit, scale in (("n", "be.fluvius.ev.count", "Private EV chargers registered with Fluvius", "chargers", 1.0),
                                               ("kva", "be.fluvius.ev.power", "Private EV chargers registered with Fluvius, power", "MVA", 1e-3)):
            sd = _sd(key, label, unit, "ev")
            series.append(sd)
            pts += [Point(sd, t, round(v, 2), 525600) for t, v in _cumulative([(t, float(r.get(field) or 0) * scale) for t, r in rows])]
    else:
        skipped.append("ev: no rows")
    return Parsed(pts, series, skipped, license_note=LICENSE_NOTE)
