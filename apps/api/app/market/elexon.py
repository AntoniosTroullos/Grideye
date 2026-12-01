"""Great Britain generation by fuel and interconnector flows from Elexon BMRS (FUELINST).

FUELINST is the instantaneous transmission-metered output by fuel type, every 5 minutes, and is
one of the GB sources open grid maps use. It needs no key. Interconnectors appear as fuel types
(``INTNEM`` = Nemo Link to Belgium, ``INTNED`` = BritNed, ``INTFR``/``INTIFA2``/``INTELEC`` = France,
...), positive = import into GB.

Limits, shown wherever the series is shown: embedded (distribution-connected) solar and wind are
not metered here, so GB renewable shares read low, and there is no price in this dataset.

Values are averaged to hourly buckets in the parser: 5-minute rows for two days would be about
11,000 stored points for no gain on an hourly map.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import httpx

from ..core.settings import get_settings
from .energy_charts import Parsed, Point, SeriesDef

URL = "https://data.elexon.co.uk/bmrs/api/v1/datasets/FUELINST/stream"
SOURCE = "elexon-bmrs"
ATTRIBUTION = "Contains BMRS data © Elexon Limited copyright and database right"
NOTE = "Transmission-metered output only: embedded solar and wind are not included, so GB renewable share reads low. No price in this dataset."

#: fuel type -> (category, group)
FUELS = {
    "CCGT": ("generation", "gas"), "OCGT": ("generation", "gas"), "COAL": ("generation", "coal"), "NUCLEAR": ("generation", "nuclear"),
    "WIND": ("generation", "wind"), "NPSHYD": ("generation", "hydro"), "BIOMASS": ("generation", "biomass"), "OIL": ("generation", "oil"),
    "OTHER": ("generation", "other"), "PS": ("storage", "storage_discharge"),
}
LABELS = {"CCGT": "Combined-cycle gas", "OCGT": "Open-cycle gas", "NPSHYD": "Hydro (non-pumped)", "PS": "Pumped storage"}
#: interconnector fuel type -> neighbour
INTERCONNECTORS = {
    "INTFR": "FR", "INTIFA2": "FR", "INTELEC": "FR", "INTNED": "NL", "INTNEM": "BE", "INTIRL": "IE", "INTEW": "IE",
    "INTGRNL": "IE", "INTNSL": "NO", "INTVKL": "DK",
}


def _sd(key: str, upstream: str, label: str, category: str, group: str) -> SeriesDef:
    return SeriesDef(key, "GB", upstream, label, category, group, "MW", SOURCE, ATTRIBUTION)


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def parse_fuelinst(payload: list | dict) -> Parsed:
    rows = payload.get("data", []) if isinstance(payload, dict) else payload
    # (series, 5-min timestamp) -> MW; several fuel types can feed one series (e.g. three French links).
    raw: dict[tuple[str, datetime], float] = defaultdict(float)
    defs: dict[str, SeriesDef] = {}
    skipped: set[str] = set()
    for row in rows or []:
        fuel = str(row.get("fuelType") or "").upper()
        value, start = row.get("generation"), row.get("startTime")
        if value is None or not start:
            continue
        if fuel in FUELS:
            category, group = FUELS[fuel]
            sd = defs.setdefault(fuel, _sd(f"gb.{fuel.lower()}", fuel, LABELS.get(fuel, fuel.title()), category, group))
        elif fuel in INTERCONNECTORS:
            code = INTERCONNECTORS[fuel]
            sd = defs.setdefault(f"flow.{code}", _sd(f"gb.flow.{code.lower()}", "interconnectors", f"Physical flow {code} → GB", "flow", code))
        else:
            skipped.add(fuel)
            continue
        raw[(sd.key, _parse_time(start))] += float(value)
    by_hour: dict[tuple[str, datetime], list[float]] = defaultdict(list)
    for (key, t), v in raw.items():
        by_hour[(key, t.replace(minute=0, second=0, microsecond=0))].append(v)
    series = {sd.key: sd for sd in defs.values()}
    points = [Point(series[key], h, sum(vs) / len(vs), 60) for (key, h), vs in sorted(by_hour.items(), key=lambda kv: (kv[0][0], kv[0][1]))]
    return Parsed(points, list(series.values()), sorted(skipped), license_note=None)


def fetch_fuelinst(start: datetime, end: datetime, sleep=time.sleep) -> list:
    """Fetch in one-day windows (the stream endpoint limits the range), retrying only on HTTP 429."""
    s = get_settings()
    out: list = []
    cursor = start
    with httpx.Client(timeout=45, headers={"User-Agent": s.ingestion_user_agent}) as client:
        while cursor < end:
            stop = min(cursor + timedelta(days=1), end)
            params = {"publishDateTimeFrom": cursor.strftime("%Y-%m-%dT%H:%M:%SZ"), "publishDateTimeTo": stop.strftime("%Y-%m-%dT%H:%M:%SZ")}
            for attempt in range(3):
                r = client.get(URL, params=params)
                if r.status_code == 429 and attempt < 2:
                    sleep(5 * (attempt + 1))
                    continue
                r.raise_for_status()
                body = r.json()
                out.extend(body.get("data", []) if isinstance(body, dict) else body)
                break
            cursor = stop
    return out
