# Grid model data of the engine

These three files are the model inputs of the grid screening (`ptdf-gridkit-v1`, `load-allocation-v1`, `dcflow-gridkit-v4`). They come from the reference project `grideye-troullos` (`origin/main`, commit `bbee715`), without a change. They are public reference data, not Elia or 50Hertz data. The same lines are in `data/reference/LICENCES.md`.

| File | Source | Licence | Attribution |
|---|---|---|---|
| `grid.json` | GridKit extract of the ENTSO-E interactive map (March 2022), through PyPSA-Eur. 220–380 kV buses, lines, links and transformers of the continental core, and the TYNDP 2020 projects. | CC BY 4.0 | "Unofficial ENTSO-E map extract processed by GridKit, redistributed by the PyPSA-Eur authors (CC BY 4.0). Not approved or endorsed by ENTSO-E." TYNDP 2020 projects: "TYNDP 2020 transmission projects as compiled by the PyPSA-Eur authors (CC BY 4.0)." |
| `power_plants.json` | WRI Global Power Plant Database v1.3.0, plants of 50 MW and more. Data to 2021. | CC BY 4.0 | "Global Power Plant Database (World Resources Institute, 2021), CC BY 4.0" |
| `population_points.json` | GeoNames cities1000 (populated places with at least 1,000 inhabitants). | CC BY 4.0 | "Population: GeoNames (geonames.org), CC BY 4.0, via the all-the-cities package" |

Limits that each result must show:

- The topology is an unofficial extract of 2022. It has no 150 kV grid and no lower voltage levels.
- The plant list stops in 2021. It does not show later closures (for example the Belgian nuclear units that closed in 2022–2025).
- Line reactance and thermal rating are typical values for each voltage level, not the real values of each line.
