# GRIDEYE Data Pipelines & Empirical Datasets

Public, reproducible data-acquisition scripts and lightweight empirical summary tables supporting **GRIDEYE** risk calibration, scenario modeling (`delay-v1`, `delay-cost-v1`, disruption economics), and PyPSA/finance validation.

> **Git hygiene:** Bulk raw downloads are stored under `data/raw/` (gitignored). Only scripts, documentation, and lightweight curated summary tables are committed to the repository.

---

## 1. Cross-Border Grid, Market, Congestion, Gas & Tender Downloader

Script: [`download_belgium_neighbors_grid_data.py`](./download_belgium_neighbors_grid_data.py)

Downloads real public datasets (zero API keys required; optional `ENTSOE_API_TOKEN` for direct ENTSO-E XML):

```bash
cd data
python download_belgium_neighbors_grid_data.py --start 2026-09-01 --end 2026-12-06 --out ./raw
```

| Folder (`data/raw/`) | Source & Licence | Coverage & Contents | Verified Run (`2026-09-01..2026-12-06`) |
|---|---|---|---|
| `belgium_elia/` | Elia Open Data (`opendata.elia.be`, Elia Open Data Licence) | Validated & realtime load (`ods001`, `ods002`), border flows (`ods026`, `ods160`), wind (`ods086`), solar (`ods210`), imbalance prices (`ods134`, `ods162`), CO2 intensity (`ods192`), generation by fuel (`ods201`). | 10 CSVs · 183,740 rows |
| `cwe_energy_charts/` | Energy-Charts / Fraunhofer ISE (republished ENTSO-E, CC BY 4.0) | Harmonized day-ahead prices, fuel generation mix, and cross-border physical flows (`cbpf`) for **BE, NL, DE-LU, FR** (full NL coverage without an ENTSO-E token). | 12 CSVs · 104,613 rows |
| `france_rte/` | RTE ODRÉ (Open Licence v2.0) | eCO2mix realtime (`2026-09-01..2026-12-06`) + consolidated definitive (`2026-06-01..2026-08-31`) national load, generation, and cross-border exchanges. | 2 CSVs · 18,132 rows |
| `germany_smard/` | SMARD / Bundesnetzagentur (CC BY 4.0) | Hourly load, residual load, solar, wind onshore/offshore, natural gas, lignite, hard coal, hydro, DE-LU day-ahead price. | 10 CSVs · 23,256 rows |
| `uk_neso_elexon/` | NESO Open Data & Elexon BMRS | Full 2026 GB historic demand & interconnectors (incl. `NEMO_FLOW` to Belgium) + 7-day `FUELINST`. | 2 CSVs · 55,680 rows |
| `congestion_jao/` | JAO Core Publication Tool | 30 days of Core flow-based `maxNetPos` & `shadowPrices` (incl. Elia binding constraints). | 2 CSVs · 10,840 rows |
| `gas_entsog/` | ENTSOG Transparency Platform | Fluxys Belgium (`BE-TSO-0001`) daily physical gas flows (entry, exit, Zeebrugge LNG). | 1 CSV · 3,201 rows |
| `weather_open_meteo/` | Open-Meteo Archive API (CC BY 4.0, non-commercial) | Hourly temperature, 100 m wind speed/direction, solar radiation, cloud cover across 6 BE/CWE hubs (incl. Belgian North Sea offshore). | 6 CSVs · 13,824 rows |
| `tenders_eu_ted/` | EU TED Search API v3 (Commission Decision 2011/833/EU) | All 2026 notices for HV cables (`31321000`), transformers (`31170000`), switchgear (`31214000`), and power lines (`45231400`) in BEL, DEU, NLD, FRA. | 1 CSV + JSON · 857 notices |

---

## 2. Historical Extreme Weather & Grid-Impact Dataset

Script: [`download_historical_weather_grid_impacts.py`](./download_historical_weather_grid_impacts.py)
Committed empirical summary: [`historical_weather_grid_events_summary.csv`](./historical_weather_grid_events_summary.csv)

```bash
cd data
python download_historical_weather_grid_impacts.py --out ./raw/historical_weather_grid_impacts --summary ./historical_weather_grid_events_summary.csv
```

Downloads (resumable, with automatic 429 exponential backoff):
1. **7-year daily ERA5 weather baseline (`2020-01-01` to `2026-12-05`, 2,531 days × 6 hubs):** Brussels onshore, Belgian North Sea offshore (Princess Elisabeth zone), Wallonia/Meuse flood corridor, North Germany (50Hertz/TenneT wind corridor), NL North Sea coast, and FR-BE Meuse nuclear corridor.
2. **9 documented European/Belgian grid-impacting weather events (2021–2025):** Hourly ERA5 meteorology paired with hourly **BE, DE-LU, NL, FR** day-ahead prices and **Belgian generation/load** (89 CSVs · 38,202 rows):

| Event | Dates | Primary Extreme | BE Price Max (€/MWh) | DE-LU Max (€/MWh) | BE Wind Min (MW) | BE Load Max (MW) |
|---|---|---|---:|---:|---:|---:|
| Benelux & Meuse/Vesdre Floods | 2021-07-11 .. 19 | 61.4 mm / 24 h rain (Wallonia) | 120.49 | 120.49 | 7.9 | 10,976.9 |
| Storms Dudley, Eunice & Franklin | 2022-02-15 .. 22 | 117.4 km/h gusts (North Sea) | 250.00 | 250.06 | 806.4 | 12,119.8 |
| European Heatwave & Drought | 2022-07-15 .. 08-20 | 36.6 °C (FR-BE border; FR €820.87) | 747.93 | 747.93 | 4.6 | 10,635.2 |
| Dec 2022 Cold Snap & Low Wind | 2022-12-08 .. 18 | -6.9 °C (Brussels) | 665.01 | 665.01 | 17.8 | 12,649.3 |
| Summer Storm Poly | 2023-07-04 .. 07 | 126.0 km/h gusts (NL/BE coast) | 156.78 | 184.13 | 39.4 | 10,029.4 |
| Storm Ciarán | 2023-10-31 .. 11-05 | 126.7 km/h gusts (North Sea) | 172.04 | 172.04 | 573.8 | 10,975.4 |
| Nov 2024 Dunkelflaute | 2024-11-03 .. 10 | Offshore wind down to 6.9 km/h | 363.11 | 820.11 | 4.1 | 11,731.4 |
| Dec 2024 Severe Dunkelflaute | 2024-12-09 .. 16 | Wind drought (NL €872.96) | 565.46 | 936.28 | 1.2 | 12,261.3 |
| Jan 2025 Cold Spell & Low Wind | 2025-01-13 .. 23 | -5.6 °C + near-zero wind | 473.28 | 583.40 | 0.8 | 13,018.7 |

All figures are directly computed from stored Open-Meteo ERA5 and Energy-Charts / ENTSO-E CSVs (no LLM estimates).
