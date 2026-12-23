# Global Intelligence Map: data and integration notes

> **Web pages since 2026-12-23.** The web app has six pages: Live Grid Map, Signals, Events, Scenarios, Settings and Logs (see [ARCHITECTURE.md](./ARCHITECTURE.md), "Web app"). The older page paths in this document (for example `/risk`, `/live-grid`, `/companies`) are no longer in the web app. The API endpoints behind them are unchanged, and the old pages are in the git history.

Owner going forward: data and integration (Apostolos). This page says what the map shows, where each part comes from, and what is still to do.

## What the page shows (`/map`)

- **Events**: live events from the last N days (top-bar time filter), not hidden as noise, not merged into another event, never synthetic unless `SHOW_SYNTHETIC_EVENTS=true`. Source: `GET /v1/map/layers?layers=events,...` in `apps/api/app/routers/intel.py`.
- **Event list** (right panel): the same events as rows, newest first, plus `unlocated_events` (events whose text names no place). Each row carries `place`, `published_at`, `publisher` and `url` of the lead independent source, and `sources` (independent source count).
- **Other layers**: companies (public reference HQs), relationships, real power plants (WRI 2021), and three synthetic layers (model grid assets, model lines, demo projects) that start switched off.

## Where events come from

Every event is built by the ingestion pipeline (`apps/api/app/ingestion/pipeline.py`) from a `Source` row. Sources that feed the map today:

| Source key | What | Scope |
|---|---|---|
| `gdelt-grid-news`, `gdelt-strategy` | GDELT DOC 2.0 news queries | English, Europe-focused |
| `gdelt-grid-security`, `gdelt-project-permits`, `gdelt-belgium` | security, permits, Belgium | BE/NL/DE/FR outlets, all languages |
| `gdelt-global-grid-threats` (new) | attacks, sabotage, drones, cyber on grids | worldwide, English |
| `gdelt-global-outages` (new) | blackouts, load shedding, large outages | worldwide, English |
| `gdelt-global-weather` (new) | storms, wildfires, heat, floods hitting grids | worldwide, English |
| `acer-news`, `ec-energy-*`, CREG/VREG/CWaPE/Brugel, 50Hertz, NESO | official feeds and newsrooms | EU, BE, DE, GB |
| `ted-grid-equipment` | EU tenders for grid equipment | BE/DE/NL/FR buyers |

The queries live in `apps/api/app/seed/seed.py` (`GDELT_SOURCES`, `CATALOGUE_SOURCES`). Live tenants pick up new or changed sources when `GET /v1/internal/bootstrap` runs (`sync_reference`); nothing else adds them.

ENTSO-E outages, Open-Meteo, JAO and ENTSOG are market feeds (`apps/api/app/market/`), stored as time series, not events, so they are not on this map yet.

## How events get a place

`apps/api/app/intel/geo.py::locate` reads the headline and text and returns a place with an honest precision: `city`, `region` (sea areas, US states, islands), `country` (centroid), or `none`. GDELT's `sourcecountry` is the outlet's country, not the event's, and is deliberately not used. A wider gazetteer re-locates recent vague events on every quality pass (`intel/quality.py::relocate`), only ever more precisely.

Words that are also common words or other places (Nice, Reading, Perth, Essen, Doel, Georgia, Jordan, Santiago) are left out on purpose: a wrong city is worse than an honest country marker.

## Known limits and next steps

1. **GDELT rate limit**: one GDELT query per refresh (`routers/admin.py`), rotating across 8 queries, so each runs every few refreshes. Calls look back 3 days to avoid gaps. Better: run GDELT from a scheduled GitHub Action with its own IP, or use the GDELT GKG/Events 15-minute files, which carry geocoded event locations (lat/lon of the place, not the outlet).
2. **Geocoding**: the gazetteer is a hand list. Next step is a proper geocoder over named places (GeoNames cities15000, CC BY 4.0) with a confidence score, keeping the honest-precision rule.
3. **English only for the global queries**: add non-English worldwide queries (ES, PT, AR, ZH) once translation of headlines exists for classification.
4. **More real event feeds**: ENTSO-E unavailability (as events on the map, at the asset's location), EEX REMIT UMMs, national outage maps (e.g. US EIA-417 / DOE OE-417 grid disturbance reports, PowerOutage.us has no open licence), ACLED for conflict near assets (licence check needed), CISA ICS advisories for cyber.
5. **Precision on the map**: several events at one country centre were fanned out client-side in the earlier web app; their spot inside the country carries no meaning, and the layer note says so.
