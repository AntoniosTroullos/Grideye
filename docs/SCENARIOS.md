# GRIDEYE — European Historical Risk Scenarios & Elia Group Reference Library

_Companion document to [CONCEPT_AND_ALIGNMENT.md](./CONCEPT_AND_ALIGNMENT.md), [PRODUCT_SPEC.md](./PRODUCT_SPEC.md), [DATA_MODEL.md](./DATA_MODEL.md), and [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)._

This document compiles **15 documented European transmission-grid and infrastructure risk incidents** across **6 risk domains** — plus **7-year empirical weather return rates (2020–2026)** and **recent Nov–Dec 2026 Belgian grid extremes** extracted directly from our downloaded datasets (`data/raw/`).

Every scenario below is structured so the entire team (**Muhammad**, **Narmin**, **Apostolos**, **Antonis**) and hackathon mentors/judges can immediately see:
1. **What happened** in another European TSO / energy system,
2. **Root causes & trigger chain**,
3. **Quantified physical, schedule, and financial impacts**,
4. **Why it can happen here** (direct Elia Belgium & 50Hertz Germany analogues),
5. **Possible solutions & mitigations** (engineering, operational, procurement, and pre-FID planning), and
6. **How GRIDEYE detects, models, and prices it** without hallucinated arithmetic or invented probabilities.

---

## Quick Alignment to the Security Risk Intelligence Challenge Brief

The challenge targets three pillars — **(1) Grid Assets**, **(2) Construction Projects**, and **(3) Future Infrastructure Planning** — to **strengthen risk assessment** and **improve future grid investment decisions**:

| Challenge Pillar | Recommended Hero Scenarios for Live Pitch | Reference EU Precedents (#) |
|---|---|---|
| **1. Construction Projects** | `Ventilus (Gezelle)` / `Boucle du Hainaut` permit & opposition halt + HV equipment shock | #13 (`SuedLink`/`SuedOstLink`), #14 (`Princess Elisabeth` HVDC / TED squeeze), #15 (Corridor protests) |
| **2. Grid Assets** | `Zeebrugge` 380 kV substation sabotage / `Lillo–Zandvliet 380 kV` N-1 / `3.5 GW` DER cyber trip | #1 (Cannes arson), #2 (Brandenburg arson), #3 (Estlink 2), #4 (Denmark cyber), #5 (Enercon KA-SAT), #6 (Iberian blackout), #7–#8 (EU grid splits) |
| **3. Future Infrastructure Planning** | West Flanders Route A vs. B corridor siting + 7-yr ERA5 storm/flood/Dunkelflaute exposure | #9 (2021 Meuse floods), #10 (North Sea storms), #11 (2022 Heatwave), #12 (CWE Dunkelflaute), #13–#15 (Siting & CAPEX) |

---

## Master Overview Table (15 EU Reference Scenarios)

| # | Domain | Historical EU Incident | Date | Observed Scale / Impact | Primary Elia / 50Hertz Analogue | `risk-taxonomy-v1` Tag |
|---:|---|---|---|---|---|---|
| 1 | Physical Sabotage | Cannes & Nice Substation Arson (FR) | May 2025 | ~160,000 households dark; HV substation fire + pylon damage | `Zeebrugge`, `Gezelle`, `Lillo–Zandvliet 380 kV` | `sabotage_physical` |
| 2 | Physical Sabotage | Brandenburg Pylon Arson — Vulkangruppe (DE) | Mar 2024 | HV pylon burned in 50Hertz/E.DIS area; industrial halt (hundreds of M€) | Antwerp port / Ghent / Brandenburg industrial feeds | `sabotage_physical` |
| 3 | Subsea & Hybrid | Estlink 2 Anchor Drag — *Eagle S* (FI–EE) | Dec 2024 | 650 MW HVDC cut; ~7–8 mo offline; €50–60M direct repair | `Nemo Link`, `Princess Elisabeth Island`, `Nautilus`, `TritonLink` | `cyber_hybrid` |
| 4 | Cyber & OT | Denmark 22-Operator Cyberattack (DK) | May 2023 | 22 energy/grid firms breached via Zyxel firewalls; forced island mode | Coordinated OT intrusion at BE/DE substations | `cyber_hybrid` |
| 5 | Cyber & DER | Viasat KA-SAT / Enercon Wind Outage (DE/EU) | Feb 2022 | ~5,800 wind turbines (>10 GW) lost remote control/monitoring | Coordinated DER / inverter trip vs. 3,000 MW FCR incident | `cyber_hybrid` |
| 6 | System Stability | Iberian Peninsula "Total Zero" Blackout (ES–PT) | Apr 2025 | ~31 GW lost for ~10 h; oscillations, voltage/reactive & cascading trips | Low-inertia / high-inverter cascading disconnection risk | `cyber_hybrid` / `grid_incident` |
| 7 | Cascading N-1 | Continental Europe Grid Split — Ernestinovo (HR/EU) | Jan 2021 | 400 kV busbar trip cascaded across 14 lines; EU split (49.74 Hz; 1.7 GW shed) | Heavy transit N-1 cascade on BE–NL / BE–DE / BE–FR borders | `grid_incident` |
| 8 | Cascading N-1 | 2006 European Blackout — Ems River (DE/EU) | Nov 2006 | Planned 380 kV disconnection cascaded across DE, FR, BE, IT (~15M homes) | N-1 trip on `Doel–Zandvliet` or `Maasbracht–Van Eyck 380 kV` | `grid_incident` |
| 9 | Extreme Weather | Meuse / Vesdre / Ahr Valley Floods (BE/DE) | Jul 2021 | 51.7–61.4 mm/24 h Wallonia rain; flooded substations & multi-week repairs | Wallonia / Meuse corridor substations & construction sites | `weather_climate` |
| 10 | Extreme Weather | North Sea Storms Eunice, Poly & Ciarán (CWE/UK) | 2022–2023 | 117–127 km/h offshore gusts; line faults & fast wind cut-out ramps | Coastal 380 kV lines & Belgian North Sea offshore wind | `weather_climate` |
| 11 | Extreme Weather | European Heatwave & French Nuclear Drought | Jul–Aug 2022 | 36.8 °C; FR nuclear cooling derates; FR €821 & BE/DE/NL €748/MWh | Overhead line thermal derating + FR–BE import reversal | `weather_climate` |
| 12 | Extreme Weather | CWE Dunkelflaute & Winter Cold Spells | 2022–2026 | BE wind down to 0.8–1.2 MW; DE-LU €936–994 / BE €869/MWh; load 13,811 MW | Compound low-wind + cold peak + outage scarcity stress | `weather_climate` |
| 13 | Permitting & Legal | German North–South HVDC Delays (`SuedLink`/`SuedOstLink`) | 2014–2026 | Multi-year permitting/court delays, undergrounding mandates & CAPEX surges | `Ventilus (Gezelle)`, `Boucle du Hainaut`, `SuedOstLink` | `permit_legal` / `environment` |
| 14 | Supply Chain & CAPEX | EU HVDC / Cable Bottleneck & Princess Elisabeth Review | 2024–2026 | Offshore converter & HV cable cost surge; massive competing EU DSO/TSO tenders | +18–30% HV equipment CAPEX shock & lead-time delays | `contractor_supply` / `cost_schedule` |
| 15 | Social & Opposition | Public Protests & Civil Assemblies Near Corridors (DE/BE/FR) | 2020–2026 | Municipal objections, petitions, site blockades & construction halts | New 380 kV corridors (`Ventilus`, `Boucle du Hainaut`, `SuedOstLink`) | `opposition` |

---

## Domain 1: Physical Sabotage & Arson on High-Voltage Assets

### Scenario 1 — Cannes & Nice HV Substation Arson and Pylon Sabotage (France, May 2025)
- **Target Pillar:** Grid Assets · **Category:** `sabotage_physical`
- **What Happened:** On May 24, 2025 (closing day of the Cannes Film Festival), a suspected arson attack struck the Tanneron high-voltage electrical substation supplying the Cannes area alongside deliberate structural damage to a nearby transmission pylon. A second substation arson attack hit Nice the following night (May 25, 2025).
- **Root Causes:** Targeted physical sabotage exploiting perimeter accessibility of unstaffed high-voltage substations and overhead transmission pylons during a high-visibility public event (dual-point attack designed to defeat simple N-1 redundancy).
- **Quantified Impacts:**
  - ~160,000 households lost electricity across Alpes-Maritimes.
  - Disruption to local rail/transport, municipal services, and major commercial venues (requiring backup generators).
  - Multi-million-euro equipment replacement and emergency mobile transformer/line restoration costs.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Belgium's 380 kV backbone has critical multi-line junctions (`Zeebrugge`, `Gezelle`, `Doel/Zandvliet`, `Mercator`, `Courcelles`) where a coordinated substation fire + adjacent line cut could simultaneously isolate regional load or sever offshore wind evacuation.
- **Possible Solutions & Mitigations:**
  - Early-warning copycat monitoring across neighboring countries (`BE`, `FR`, `DE`, `NL`) when arson/sabotage clusters appear in news or extremist communiqués.
  - Perimeter intrusion detection (thermal cameras, vibration sensors, drone detection) prioritized at high-criticality N-1/N-2 substations.
  - Strategic pooling of mobile transformers, rapid-erection emergency pylons, and physical fire-wall separation between redundant busbars.
- **How GRIDEYE Handles It:**
  - `GET /v1/risk/threats` flags regional sabotage/arson items and computes straight-line distance to the nearest Elia substation and project.
  - `GET /v1/risk/exposure` identifies nearby 220–380 kV lines, substations, and power plants.
  - `POST /v1/risk/scenario/run` (`dcflow-gridkit-v1`) simulates `"Zeebrugge substation out of service for 3 days with low wind"` in ~0.3 s, displaying islanded load, overloaded corridors on `impact-map.tsx`, and socioeconomic loss at **Belgian VoLL (€16,033/MWh, Commission Decision (EU) 2022/639)**.

### Scenario 2 — Brandenburg Pylon Arson Attack / Vulkangruppe (Germany, March 2024)
- **Target Pillar:** Grid Assets & Construction Projects · **Category:** `sabotage_physical`
- **What Happened:** On March 5, 2024, the far-left extremist group *Vulkangruppe* claimed responsibility for burning a high-voltage electricity pylon near Grünheide, Brandenburg (inside the 50Hertz / E.DIS eastern German operating area).
- **Root Causes:** Ideologically motivated physical sabotage against industrial grid-connection infrastructure, targeting an exposed pylon outside a fenced industrial site.
- **Quantified Impacts:**
  - Power severed to Tesla's Gigafactory Berlin-Brandenburg (~12,000 workers evacuated) and neighboring residential communities.
  - Multi-day industrial production halt causing **hundreds of millions of euros** in downstream economic losses, plus emergency TSO/DSO pylon rebuilding.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Directly occurred in **50Hertz's control area** (Elia Group's German TSO!). Identical vulnerability exists on dedicated HV feeds serving **Antwerp's petrochemical cluster**, **Ghent steel/industrial corridor**, Brussels data centers, and active construction sites (`SuedOstLink`, `Ventilus`).
- **Possible Solutions & Mitigations:**
  - Track activist/extremist threat signals near major industrial connections and new grid construction corridors (`risk-taxonomy-v1` multilingual DE/NL/FR/EN patterns).
  - Dual-corridor undergrounding of the final spur feeding critical industrial/data-center hubs so a single pylon cannot cause total outage.
  - Pre-positioned rapid-restoration kits and coordinated police/TSO patrol escalation when threat signals spike.
- **How GRIDEYE Handles It:** Multilingual DE/NL/FR/EN ingestion (`gdelt-grid-security`) → `GET /v1/risk/threats` → `line_outage` simulation in `dcflow-gridkit-v1` + industrial VoLL & PyPSA market cost check.

---

## Domain 2: Subsea Cable & Maritime Hybrid Threats

### Scenario 3 — Estlink 2 HVDC Subsea Cable Anchor Drag (*Eagle S*, Finland–Estonia, Dec 2024)
- **Target Pillar:** Grid Assets & Future Infrastructure Planning · **Category:** `cyber_hybrid`
- **What Happened:** On December 25, 2024, the 650 MW **Estlink 2** subsea HVDC interconnector between Finland and Estonia tripped offline after the Cook Islands-flagged tanker *Eagle S* (linked to the Russian "shadow fleet") dragged its anchor across the seabed for tens of kilometers, severing Estlink 2 and four telecom cables.
- **Root Causes:** Hybrid maritime threat / shadow-fleet vessel operating with dragged anchor over lightly buried subsea energy corridors in shallow, heavily trafficked waters.
- **Quantified Impacts:**
  - **650 MW** of cross-border HVDC capacity lost immediately (~65% of FI–EE interconnector capacity).
  - **~7–8 months outage duration** (commercial operation only restored in August 2025 after specialized vessel repairs by Nexans).
  - **€50M–€60M direct physical repair cost** (split between Fingrid and Elering), plus **hundreds of millions of euros** in regional wholesale electricity price divergence between Finland and the Baltics over winter/spring 2025.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** The **Belgian North Sea** is one of the busiest shipping lanes on Earth (approach to Antwerp/Zeebrugge/Rotterdam) and hosts:
  - **Nemo Link** (1,000 MW BE–GB HVDC interconnector),
  - **Belgian Offshore Wind Zone** (~2.26 GW operational) and **Princess Elisabeth Island** (up to 3.5 GW future offshore hub),
  - Planned hybrid interconnectors **Nautilus (BE–GB)** and **TritonLink (BE–DK)**, plus 50Hertz's Baltic offshore links (`Kriegers Flak`, `HansA PowerBridge`).
- **Possible Solutions & Mitigations:**
  - Integrate maritime/hybrid news & AIS-anomaly alerts into TSO situational awareness before anchor-drag damage occurs.
  - Deeper seabed cable burial, rock-dump armoring at shipping-lane crossings, and distributed acoustic sensing (DAS) along cable fibers.
  - Pre-contracted repair-vessel standby agreements and spare HVDC cable joints/sections (reducing 7–8 month repair downtime by 30–50%).
  - Route diversity for future export cables (`Nautilus`, `TritonLink`) so one dragged anchor cannot cut multiple corridors simultaneously.
- **How GRIDEYE Handles It:**
  - `risk-taxonomy-v1` detects `"shadow fleet"`, `"schaduwvloot"`, `"anchor drag"`, `"subsea cable"` in `cyber_hybrid`.
  - `POST /v1/risk/scenario/run` + `POST /v1/risk/scenario/pypsa` (`zonal-map-v1`) translates a cross-border interconnector outage directly into weekly Belgian & CWE wholesale price spikes, system cost delta, and congestion hours.
  - `delay-cost-v1` quantifies €50–60M+ repair/mitigation CAPEX vs. multi-month socioeconomic & congestion cost savings.

---

## Domain 3: Cyberattacks, Coordinated OT Intrusions & DER Stability

### Scenario 4 — Denmark Coordinated 22-Operator Energy Cyberattack (May 2023)
- **Target Pillar:** Grid Assets · **Category:** `cyber_hybrid`
- **What Happened:** In May 2023, Denmark suffered the largest coordinated cyberattack in its history: attackers exploited critical vulnerabilities (including zero-days and CVE-2023-28771) in internet-facing Zyxel firewalls across **22 Danish energy and district-heating infrastructure operators** simultaneously (documented by SektorCERT).
- **Root Causes:** Shared third-party OT/perimeter hardware monoculture (unpatched/zero-day firewalls exposed to the internet) combined with coordinated state-linked reconnaissance (suspected Sandworm links).
- **Quantified Impacts:**
  - Attackers achieved access to Industrial Control Systems (ICS) at multiple sites.
  - Several operators had to proactively disconnect from external networks and operate in **"island mode"** to prevent cascading physical sabotage.
  - High incident-response, forensics, and hardware-replacement costs across the sector.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Belgium and Germany have dense interconnections between Elia/50Hertz, DSOs (`Fluvius`, `ORES`, `RESA`, `Sibelga`, `E.DIS`), and hundreds of third-party renewable/storage aggregators sharing common firewall, SCADA, or RTU vendors.
- **Possible Solutions & Mitigations:**
  - Early intelligence tracking of vendor-specific OT CVEs and cross-border CERT advisories linked to Elia's supplier/equipment profiles.
  - Strict IT/OT air-gapping, zero-trust remote access, and vendor diversity for substation protection/telemetry gateways.
  - Pre-rehearsed manual/islanded fallback procedures and substation outage contingency screening.
- **How GRIDEYE Handles It:** `risk-taxonomy-v1` (`cyber_hybrid`) + company/supplier profiles linking compromised OT vendors to exposed assets + `substation_outage` contingency screening in `dcflow-gridkit-v1`.

### Scenario 5 — Viasat KA-SAT / Enercon Wind Turbine Cyber Outage (Germany/EU, Feb 2022)
- **Target Pillar:** Grid Assets · **Category:** `cyber_hybrid`
- **What Happened:** On February 24, 2022, a destructive cyberattack against Viasat's KA-SAT satellite broadband network (targeting Ukrainian military comms) caused massive collateral damage across Europe, wiping satellite modems used by **~5,800 Enercon wind turbines** across Germany and Central Europe.
- **Root Causes:** Single-point-of-failure telecommunications dependency (satellite modems) for remote telemetry, curtailment, and redispatch control of utility-scale renewable generation.
- **Quantified Impacts:**
  - **>10 GW** of European wind generation lost remote monitoring and control capabilities simultaneously (turbines continued spinning in autonomous mode, depriving TSOs of automated curtailment/redispatch control during high-wind events).
  - Weeks of manual field-technician truck rolls to physically swap modems or migrate to cellular (LTE) backup links.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Both **50Hertz** (massive onshore/offshore wind + PV) and **Elia** (growing Flemish/Walloon rooftop PV, batteries in our Fluvius dataset, and offshore wind) increasingly depend on cloud-connected inverters, gateways, and telecom links for curtailment and congestion management. A compromised cloud/inverter fleet disconnecting simultaneously is a top European TSO threat.
- **Possible Solutions & Mitigations:**
  - Dual-path resilient communications (terrestrial + cellular + private radio) for >1 MW generation assets and substations.
  - Cyber-security certification and local autonomous grid-forming/ride-through defaults for inverter fleets (NIS2 / Network Code on Cybersecurity).
  - Pre-modeled rapid reserve adequacy checks against Continental Europe's **3,000 MW FCR reference incident**.
- **How GRIDEYE Handles It:** Built directly into `apps/api/app/risk/simulate.py` (`generation_trip` disruption)! Prompt `"Cyber attack trips 3.5 GW of solar inverters in Germany"` automatically checks against the **3,000 MW FCR reference incident**, models synchronous-area reserve replacement across the 220–380 kV grid, and queues PyPSA zonal dispatch confirmation.

### Scenario 6 — Iberian Peninsula "Total Zero" Blackout (Spain & Portugal, April 2025)
- **Target Pillar:** Grid Assets & Future Infrastructure Planning · **Category:** `grid_incident` / `cyber_hybrid`
- **What Happened:** On April 28, 2025, continental Spain and Portugal suffered a historic grid collapse ("total zero") disconnecting the Iberian Peninsula from the rest of Continental Europe.
- **Root Causes (ENTSO-E Expert Panel):** A complex chain of interacting factors — inter-area power oscillations, insufficient voltage and reactive power control margins under very high inverter-based generation, rapid generation output reductions, and cascading generator disconnections in Spain.
- **Quantified Impacts:**
  - **~31 GW** of load lost across Spain and Portugal for approximately **10 hours** (full black-start restoration required).
  - Severe disruption to rail, aviation, telecoms, hospitals, payments, and industry across tens of millions of citizens; multi-billion-euro socioeconomic VoLL loss.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Belgium (with retiring nuclear units + rapid solar/offshore wind growth) and 50Hertz (frequently >100% renewable share in eastern Germany) face the exact same structural transition toward low synchronous inertia and high inverter-based resources (IBRs).
- **Possible Solutions & Mitigations:**
  - Invest in **synchronous condensers**, **grid-forming (GFM) batteries/HVDC converters**, and stronger cross-border AC/HVDC interconnectors (`ALEGrO`, `Nautilus`, `TritonLink`) to provide inertia, fault current, and voltage support.
  - Real-time wide-area oscillation monitoring (PMUs) and stricter inverter fault-ride-through compliance audits.
- **How GRIDEYE Handles It:** `dcflow-gridkit-v1` explicitly screens large simultaneous generation trips against the 3,000 MW FCR threshold while transparently stating its steady-state modeling boundary (*"Steady state only: frequency dynamics, inertia, voltage and oscillations (the mechanisms of the 2025 Iberian blackout) are not modelled"*) — flagging high-IBR stress conditions for dynamic EMT/RMS engineering studies.

---

## Domain 4: Cascading N-1 Trips & Cross-Border Grid Splits

### Scenario 7 — Continental Europe Synchronous Grid Split (Croatia / EU, Jan 8, 2021)
- **Target Pillar:** Grid Assets · **Category:** `grid_incident`
- **What Happened:** At 14:05 CET on January 8, 2021, a single busbar-coupler protection trip at the **Ernestinovo 400 kV substation** in Croatia triggered cascading thermal overloads across 14 transmission elements in ~60 seconds, splitting the Continental European synchronous grid into two separate islands (Northwest under-frequency, Southeast over-frequency).
- **Root Causes:** High cross-border west-to-east/southeast-to-northwest transit flows coupled with an unexpected internal busbar-coupler failure creating an N-2-equivalent cascade before operators could redispatch.
- **Quantified Impacts:**
  - Frequency in the Northwest area (including Belgium, France, Germany, Netherlands) plunged to **49.74 Hz** (missing 6.3 GW of power).
  - Automatic shedding of **1.7 GW** of contracted interruptible industrial load in France and Italy plus emergency support from Nordic and GB HVDC links (incl. **Nemo Link**!) prevented a continent-wide blackout.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Belgium sits at the exact transit crossroads of CWE (FR ↔ BE ↔ NL ↔ DE ↔ GB). Our own downloaded JAO Core data (`Nov–Dec 2026`) shows Elia experienced **1,023 binding CNEC hours in 30 days**, led by **`Doel – Zandvliet 380.25`** (107 binding hours, peak **€516/MW shadow price** under `N-1 Lillo – Zandvliet 380.66`) and **`Maasbracht – Van Eyck 380`** (101 binding hours).
- **Possible Solutions & Mitigations:**
  - Dynamic line rating (DLR), phase-shifting transformers (`PST Van Eyck` already bound 32 times in our 30-day JAO data!), and remedial action schemes (RAS).
  - Accelerate internal 380 kV backbone reinforcement (`Ventilus`, `Boucle du Hainaut`) to relieve border bottlenecks.
- **How GRIDEYE Handles It:** `ptdf-gridkit-v1` (N-1 LODF screening) + `dcflow-gridkit-v1` (`line_outage` on `Lillo–Zandvliet` or `Maasbracht–Van Eyck`) + live JAO Core shadow-price feed.

### Scenario 8 — 2006 European Cascading Blackout (Ems River 380 kV, Germany/EU, Nov 2006)
- **Target Pillar:** Grid Assets · **Category:** `grid_incident`
- **What Happened:** On November 4, 2006, a planned temporary switch-off of a 380 kV line across the Ems River in northern Germany (to let a cruise ship pass) occurred without synchronized cross-border N-1 security reassessment across neighboring TSOs, triggering cascading line trips from northern Germany across western Europe.
- **Root Causes:** Uncoordinated cross-border outage planning, insufficient real-time TSO-to-TSO situational awareness, and high east-to-west wind power transit flows.
- **Quantified Impacts:**
  - Split Continental Europe into three islands; **~15 million European households** lost power across Germany, France, Belgium, Italy, Spain, and Austria for up to 2 hours.
  - Led directly to modern Regional Coordination Centres (CoReso in Brussels, TSCNET) and Flow-Based Market Coupling.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Belgium routinely handles massive transit flows — our downloaded Elia `ods026` data shows extreme net cross-border flows hitting **-6,265 MW on Oct 14, 2026** (`NL -3,142 MW`, `FR -1,754 MW`, `DE -985 MW`, `UK -460 MW`). Unplanned contingencies during high transit remain a primary operational risk.
- **Possible Solutions & Mitigations:** Cross-border outage transparency (ENTSO-E A77/A78/A80), real-time flow-based congestion monitoring (JAO Core), and pre-event contingency simulation.
- **How GRIDEYE Handles It:** Unified cross-border telemetry (`BE`, `NL`, `DE`, `FR`, `GB`) + ENTSO-E outage ingestion (`outages-v1`) + JAO Core congestion + instant `dcflow-gridkit-v1` N-1 stress testing.

---

## Domain 5: Extreme Weather & Compound Climate Shocks *(Empirically Quantified in Our Data)*

All four scenarios below are backed by **452,345 rows of real downloaded ERA5 meteorology (2020–2026), ENTSO-E / Energy-Charts CWE prices & generation, and Elia Open Data** (`data/historical_weather_grid_events_summary.csv` & `data/raw/`).

### Empirical 7-Year Extreme Hazard Frequencies (`2020-01-01` to `2026-12-05`, 2,531 days)
*(Used in GRIDEYE as transparent empirical base rates — never LLM-invented probabilities!)*

| Hazard | Empirical Threshold | Observed Days (6.9 yrs) | Empirical Rate | Worst Observed Day in Data |
|---|---|---:|---:|---|
| **North Sea Windstorm** | Offshore gusts ≥ 90 km/h | 70 days | **10.1 days/yr** | `2023-11-02` (**126.7 km/h**, Storm Ciarán) |
| **Heatwave / Thermal Derate** | Brussels Tmax ≥ 32 °C | 30 days | **4.3 days/yr** | `2026-06-26` (**37.0 °C**) & `2022-07-19` (**36.8 °C**) |
| **Winter Dunkelflaute** | Nov–Feb offshore wind ≤ 22 km/h & solar ≤ 3 MJ/m² | 21 days | **3.0 days/yr** | `2020-01-22`, `2024-11-06`, `2025-01-15`, `2026-12-05` |
| **Deep Freeze** | Brussels Tmin ≤ -5 °C | 19 days | **2.7 days/yr** | `2021-02-10` (**-8.5 °C**) & `2022-12-15` (**-6.9 °C**) |
| **Extreme Flood Rain** | Wallonia/Meuse ≥ 25 mm/day | 7 days | **1.0 day/yr** | `2023-06-22` (**71.5 mm**) & `2021-07-14` (**51.7 mm**) |

### Scenario 9 — Benelux, Meuse/Vesdre & Ahr Valley Extreme Floods (Belgium & Germany, July 2021)
- **Target Pillar:** Grid Assets & Future Infrastructure Planning · **Category:** `weather_climate`
- **What Happened:** Stalled low-pressure weather dumped record rain across eastern Belgium (Wallonia / Meuse / Vesdre valleys) and western Germany (Ahr / Erft valleys) from July 11–19, 2021 (**51.7 mm single-day / 61.4 mm 24 h** at our Wallonia hub; locally >150 mm).
- **Root Causes:** Extreme convective + stalled frontal rainfall overwhelming river basins where historic substations, cable trenches, and access roads sit on valley floors.
- **Quantified Impacts:**
  - Flooding of HV/MV substations and distribution cabinets across Wallonia & western Germany; tens of thousands lost electricity, some for days to weeks due to destroyed road access and water-damaged switchgear.
  - Multi-billion-euro regional infrastructure damage; long civil-works and restoration delays.
- **Why It Can Happen Here:** Happened **directly in Belgium** (and a second 71.5 mm Wallonia spike occurred on June 22, 2023 in our ERA5 data!). Critical for future substation siting (`Boucle du Hainaut` and Wallonia reinforcements).
- **Possible Solutions & Mitigations:** Elevate switchgear/control rooms above 1-in-200-year flood plains, integrate flood-zone GIS layers into `siting-v1` before FID, pre-position mobile substations, and build waterproof cable ducts.
- **How GRIDEYE Handles It:** Historical ERA5 weather + `substation_outage` simulation in `dcflow-gridkit-v1` + `siting-v1` corridor screen (explicitly flagging flood-layer integration status) + `delay-cost-v1` restoration/construction delay valuation.

### Scenario 10 — North Sea Windstorms Eunice (2022), Poly (2023) & Ciarán (2023)
- **Target Pillar:** Grid Assets & Construction Projects · **Category:** `weather_climate`
- **What Happened:** Severe North Sea cyclones hit Belgium, Netherlands, GB, northern France, and Germany with offshore gusts reaching **117.4 km/h** (Eunice, Feb 2022), **126.0 km/h** (Poly, Jul 2023 — rare mid-summer gale), and **126.7 km/h** (Ciarán, Nov 2023).
- **Root Causes:** Explosive cyclogenesis across the English Channel / North Sea combined with wind turbines hitting high-speed cut-out (>25 m/s / 90 km/h) and flying debris / tree-fall striking overhead lines.
- **Quantified Impacts:**
  - Rapid multi-GW wind generation ramps / cut-out swings; BE day-ahead prices peaked at **€250.0/MWh** (NL **€277.0/MWh**) during Eunice; hundreds of thousands of outages in FR/UK/NL; halted offshore marine installation windows (delaying offshore wind/island works).
- **Why It Can Happen Here:** Offshore gusts ≥ 90 km/h occur **10.1 days/year** at the Belgian North Sea hub — directly affecting **Princess Elisabeth Island** offshore construction vessels and coastal 380 kV corridors (`Ventilus`).
- **Possible Solutions & Mitigations:** High-wind storm-control ride-through curves on offshore wind farms (gradual derating instead of cliff-edge 25 m/s shutdown), vegetation corridor management, reinforced pylon wind-loading specs, and weather-window contingency buffers in offshore CAPEX schedules.
- **How GRIDEYE Handles It:** Open-Meteo 100 m offshore wind feed + `line_derate` / `high_wind` stress in `dcflow-gridkit-v1` + `delay-v1` weather-climate construction downtime modeling.

### Scenario 11 — European Heatwave & French Nuclear River-Cooling Drought (July–Aug 2022)
- **Target Pillar:** Grid Assets & Future Infrastructure Planning · **Category:** `weather_climate`
- **What Happened:** Persistent 36–37 °C heatwaves and severe river drought across France, Belgium, and Germany (July 15 – Aug 20, 2022; **36.8 °C** in Brussels / **36.6 °C** at FR–BE Meuse border; and **37.0 °C** again on June 26, 2026 in our data!).
- **Root Causes:** High river temperatures and low flows forced French nuclear output restrictions along the Rhône/Loire/Meuse (compounding corrosion-inspection outages), while high ambient air temperatures reduced overhead transmission line thermal ratings (line sag).
- **Quantified Impacts (from our downloaded data):**
  - France flipped from Europe's traditional exporter into a massive net importer from Belgium, Germany, and GB.
  - **France peaked at €820.87/MWh**; **Belgium, DE-LU, and NL all hit €747.93/MWh** (with Belgian 5-week *average* price surging to **€360.31/MWh** while Belgian wind dropped as low as **4.6 MW**).
- **Why It Can Happen Here:** Belgian 380 kV lines face thermal sag limits during >32 °C heatwaves (**4.3 days/year**), while Belgian import/export flows reverse sharply whenever French nuclear availability drops.
- **Possible Solutions & Mitigations:** High-temperature low-sag (HTLS) conductors, Dynamic Line Rating (DLR) sensors on critical cross-border lines, and cross-border adequacy planning under simultaneous FR nuclear + heatwave stress.
- **How GRIDEYE Handles It:** `line_derate` + `high_solar` / `high_demand` in `dcflow-gridkit-v1` + `pypsa-zonal-v1` multi-country dispatch price/flow impact.

### Scenario 12 — Compound CWE Dunkelflaute, Cold Snaps & Real-Time Scarcity (`2022–2026`, incl. Dec 3–5, 2026!)
- **Target Pillar:** Grid Assets & Future Infrastructure Planning · **Category:** `weather_climate`
- **What Happened:** Multi-day winter high-pressure systems produced fog, freezing temperatures, and near-zero wind across Belgium, Germany, and the Netherlands:
  - **Dec 2022 Cold Snap:** -6.9 °C Brussels, BE load **12,649 MW**, BE mean **€387/MWh** (max **€665**, FR **€753**).
  - **Nov & Dec 2024 Dunkelflaute:** BE wind collapsed to **4.1 MW** and **1.2 MW**; **DE-LU hit €820 and €936.28/MWh**, **NL €872.96/MWh**, **BE €565.46/MWh**.
  - **Jan 2025 Cold + Low Wind:** -5.6 °C, BE wind **0.8 MW**, BE peak load **13,019 MW**, DE-LU **€583/MWh**.
  - **Latest Live Extremes in Our Own Data (Nov–Dec 2026):**
    - **Nov 9, 2026 (18:30 UTC):** Belgian system imbalance hit **-1,342 MW**, pushing Elia's imbalance price to **€1,234.3/MWh**.
    - **Nov 26, 2026 (10:00 UTC):** Belgian peak load reached **13,811 MW** (+ €1,000/MWh imbalance at 16:30 UTC).
    - **Dec 3, 2026:** CWE day-ahead prices surged to **DE-LU €994.2 / NL €929.6 / BE €869.2 / FR €864.9/MWh** with **-€356.4/MWh FR–BE decoupling**, followed by a **-€1,000/MWh** imbalance swing on Dec 4 and a **Dunkelflaute on Dec 5** (`16.9 km/h` offshore wind, `1.44 MJ/m²` solar)!
- **Root Causes:** Structural reliance on correlated North Sea wind + solar across CWE combined with cold-driven heating demand and limited interconnector headroom during binding congestion.
- **Quantified Impacts:** Extreme wholesale & balancing price spikes (€500–€1,234/MWh), acute adequacy stress if a single nuclear unit or interconnector trips simultaneously.
- **Possible Solutions & Mitigations:** Multi-day flexible capacity (CRM, gas/hydrogen peakers, grid-scale BESS, demand response), expanded cross-border HVDC interconnectors (`Nautilus`, `TritonLink`), and compound-event adequacy testing (outage *during* Dunkelflaute).
- **How GRIDEYE Handles It:** `low_wind` + `high_demand` conditions in `dcflow-gridkit-v1` + `pypsa-zonal-v1` + live Elia Open Data (`ods001`, `ods134`, `ods026`) + Open-Meteo weather forecasts.

---

## Domain 6: Permitting, Legal, Opposition & Supply-Chain Cost Escalation

### Scenario 13 — German North–South HVDC Permitting & Legal Delays (`SuedLink` / `SuedOstLink`, 2014–2026)
- **Target Pillar:** Construction Projects & Future Infrastructure Planning · **Category:** `permit_legal` / `environment`
- **What Happened:** Germany's flagship north–south HVDC wind-evacuation corridors (`SuedLink`, `SuedOstLink` — co-built by **50Hertz** and TenneT) suffered multi-year schedule delays after intense regional political/municipal opposition forced a statutory switch from overhead lines to underground DC cables, followed by protracted *Planfeststellung* permitting, environmental/Natura 2000 reviews, and landowner lawsuits.
- **Root Causes:** Legal appeals at administrative courts, protected-species/habitat constraints, and contested overhead-vs-underground routing decisions.
- **Quantified Impacts:**
  - Commissioning pushed back by **4–6+ years** relative to early plans.
  - Multi-billion-euro CAPEX escalation (underground HVDC costs several times overhead lines) plus **billions of euros per year** in German north–south congestion & wind curtailment/redispatch costs while the lines wait to be energized.
- **Why It Can Happen Here (Elia / 50Hertz Analogue):** Happening **right now** on **Elia's Ventilus (Gezelle substation)** in West Flanders, **Boucle du Hainaut** in Wallonia, and **50Hertz's SuedOstLink** — all tracked natively in `grid_projects.py`!
- **Possible Solutions & Mitigations:**
  - Early pre-FID corridor risk screening (`siting-v1`) avoiding dense opposition, Natura 2000, and contested municipal pockets before filing permit applications.
  - Continuous multilingual monitoring of Council of State (*Raad van State* / *Conseil d'État*) and RvVb filings (`risk-radar-v1`).
  - Proactive environmental mitigation budgets and community benefit agreements priced upfront via **Mitigation BCR** (`delay-cost-v1`).
- **How GRIDEYE Handles It:** **Fully implemented in Wave 1!** `risk-radar-v1` permit ladder (`appeal_filed` → `suspended` → `annulled`) → `delay-v1` (transparent base/stressed/severe schedule slip months) → `delay-cost-v1` (CAPEX overrun, NPV/IRR erosion, Mitigation BCR & explicit-weight `E[ΔNPV]`) on `/risk` → **Delay & budget** tab.

### Scenario 14 — European HVDC / Cable Supply Bottleneck & Offshore CAPEX Escalation (BE/EU, 2024–2026)
- **Target Pillar:** Construction Projects & Future Infrastructure Planning · **Category:** `contractor_supply` / `cost_schedule`
- **What Happened:** Simultaneous European offshore wind and grid expansion created severe factory slot shortages and steep price inflation for HVDC cables, converter stations, and large power transformers — directly contributing to Elia's public review of the HVDC scope on **Princess Elisabeth Island** after sharp cost increases.
- **Root Causes:** Concentrated global supplier base (Prysmian, Nexans, NKT, Siemens Energy, Hitachi Energy, GE Vernova), raw-material volatility (copper, aluminum, electrical steel), and multi-hundred-million-euro competing utility tenders across Europe.
- **Quantified Impacts (Verified in Our Own Downloaded Data):**
  - Our **857 downloaded 2026 EU TED equipment tenders** (`BEL`, `DEU`, `NLD`, `FRA`) show massive competing multi-year capacity lockups: **Alliander (NL) €1,610M cables**, **Stedin (NL) €743M cables**, **Enedis (FR) €719M & €532M power lines**, **Enexis (NL) €450M transformers**.
  - Equipment escalation of **+15% to +30%** on a €1.2B offshore/interconnector asset adds **€90M–€180M** directly to CAPEX before counting schedule-delay carrying costs.
- **Why It Can Happen Here:** Already directly impacts **Princess Elisabeth Island**, **Nautilus**, **TritonLink**, and **SuedOstLink**.
- **Possible Solutions & Mitigations:**
  - Multi-year framework agreements and early factory-slot reservations before competing TSO tenders soak up capacity.
  - Qualify secondary/alternative HV cable and transformer suppliers (`discover_partners` tool in GRIDEYE) and standardize equipment specs across Elia + 50Hertz.
  - Modular phasing (e.g., building HVAC first while hedging HVDC converter procurement) evaluated via `POST /v1/scenarios/compare` (`finance-v2`).
- **How GRIDEYE Handles It:** EU TED v3 tender ingestion + supplier company profiles + `delay-cost-v1` / `finance-v2` CAPEX overrun waterfall (`baseline + equipment_shock + delay_carrying`) & side-by-side mitigation comparison.

### Scenario 15 — Local Opposition, Municipal Objections & Site Blockades (BE/DE/FR, 2020–2026)
- **Target Pillar:** Construction Projects & Future Infrastructure Planning · **Category:** `opposition`
- **What Happened:** Across Belgium (Flemish & Walloon mayors and resident action groups on 380 kV routes), Germany (*Bürgerinitiativen* and registered public assemblies), and France (*riverains* and local coalitions), organized civic opposition has repeatedly delayed public inquiries, triggered permit appeals, or disrupted construction access.
- **Root Causes:** Perceived visual/EMF/property-value impacts, late stakeholder engagement, and unaddressed routing alternatives.
- **Quantified Impacts:** Extended consultation periods (+3–12 months), forced route redesigns or partial undergrounding (+20–50% corridor CAPEX), and elevated site security/standby costs during works.
- **Why It Can Happen Here:** Directly observed around **Ventilus** (West Flanders), **Boucle du Hainaut** (Hainaut), and **50Hertz** corridors (tracked via multilingual press, public assembly datasets, and `risk-taxonomy-v1` opposition rules).
- **Possible Solutions & Mitigations:**
  - Screen public opposition density early via `siting-v1` when choosing between candidate corridors.
  - Pair transparent EMF/health communication, local co-benefits, and early municipal co-design before the formal public inquiry stage.
  - Maintain strict privacy ethics: track institutional/community signals only — **never personal data or individual protesters**, and keep social listening strictly `UNVERIFIED` under `scoring-v2`.
- **How GRIDEYE Handles It:** `risk-taxonomy-v1` (`opposition` in EN/NL/FR/DE) + `scoring-v2` (social posts never corroborate; Reddit keeps community `r/<name>` only, no usernames) + `siting-v1` corridor comparison + `delay-v1` schedule-buffer estimation.

---

## Governance & Credibility Guardrails (How to Present These Scenarios to Elia Judges)

1. **No Hallucinated Math or Probabilities:** All € impacts (`NPV`, `IRR`, `CAPEX breakdown`, `BCR`, `Belgian VoLL €16,033/MWh`, `PyPSA system cost`) run in deterministic Python engines. Multi-case exposure uses **explicit user-set weights** or **7-year empirical ERA5 frequencies** — never LLM-invented probabilities.
2. **Honest Evidence & Origin Labels:** Every fact carries `data_origin` (`live`, `public_reference`, `model`, `user`, `synthetic`). Unverified rumours and social posts stay explicitly labelled **UNVERIFIED** (`scoring-v2`).
3. **Clear Physics Boundaries:** `dcflow-gridkit-v1` provides instant (~0.3 s) steady-state 220–380 kV screening; PyPSA confirms weekly zonal market economics; dynamic stability phenomena (like the 2025 Iberian oscillation/inertia collapse) are explicitly flagged as requiring dedicated EMT/RMS operational studies.
4. **Access Control & Privacy:** Site- and community-level situational awareness only (no personal data on protesters or individuals), with server-side RBAC enforced before any AI tool runs.
