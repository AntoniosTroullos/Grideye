import { NextResponse } from "next/server";
import ods121Json from "../../../../data/elia-substations-ods121.json";
import gridJson from "@/data/grid.json";
import plantsJson from "@/data/power_plants.json";

type RawBus = {
  id: number;
  name?: string | null;
  country: string;
  kv: number;
  lat: number;
  lon: number;
  symbol?: string | null;
  uc?: boolean;
};

type RawLine = {
  id: number;
  b0: number;
  b1: number;
  kv: number;
  circuits?: number;
  km?: number;
  tie?: boolean;
  uc?: boolean;
  coords: [number, number][];
};

type RawLink = {
  id: number;
  b0: number;
  b1: number;
  name?: string | null;
  km?: number;
  uc?: boolean;
  coords: [number, number][];
};

type RawPlant = {
  id: string;
  name: string;
  fuel: string;
  capacity_mw: number;
  lat: number;
  lon: number;
  country: string;
  owner?: string;
};

type RawOds121 = {
  id: string;
  name: string;
  type: string;
  lat: number;
  lon: number;
};

type GeoLineFeature = {
  type: "Feature";
  id?: string | number;
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: Record<string, unknown>;
};

type GeoPointFeature = {
  type: "Feature";
  id?: string | number;
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: Record<string, unknown>;
};

type GeoPolygonFeature = {
  type: "Feature";
  id?: string | number;
  geometry: { type: "Polygon"; coordinates: [number, number][][] };
  properties: Record<string, unknown>;
};

export type PlantStatus = "active" | "under_construction" | "decommissioning";

export type BelgiumPlant = {
  id: string;
  name: string;
  fuel: "Nuclear" | "Offshore Wind" | "Wind" | "Hydro" | "Gas" | "Solar" | "Biomass" | "BESS" | "Other";
  capacity_mw: number;
  status: PlantStatus;
  lat: number;
  lon: number;
  operator: string;
  grid_level: "TSO 380 kV" | "TSO 220/150 kV" | "Offshore HVDC/AC" | "DSO / 70 kV";
};

type BelgiumGridPayload = {
  dataset: string;
  license: string;
  attribution: string;
  as_of: string;
  summary: {
    active_lines: number;
    inactive_lines: number;
    hvdc_links: number;
    substations: number;
    elia_ods121_nodes: number;
    plants: number;
    active_plants: number;
    offshore_wind_mw: number;
    nuclear_active_mw: number;
    total_plant_mw: number;
    dso_operators: number;
  };
  lines: { type: "FeatureCollection"; features: GeoLineFeature[] };
  substations: { type: "FeatureCollection"; features: GeoPointFeature[] };
  dsoZones: { type: "FeatureCollection"; features: GeoPolygonFeature[] };
  plants: BelgiumPlant[];
};

let cached: BelgiumGridPayload | null = null;

// No line has the state "maintenance" (user review, 2026-12-10): the two lines that had it were picked
// by hand, and Elia's unavailability data (Open Data ods203) has no record for them. The real records
// name their two stations, and only 2 of the 80 lines in them match a line of this grid model by name,
// so they belong to the Outages layer (a line between two Elia stations), not to this route.

// The operator of the other end of a line that leaves Belgium, by the country of its bus.
// The grid model has 5 lines to France, 2 to the Netherlands and 1 to Luxembourg (the 220 kV lines
// from Aubange go to the grid of Sotel, which has a link to Creos).
const NEIGHBOUR_TSO: Record<string, string> = {
  FR: "RTE",
  NL: "TenneT",
  LU: "Sotel / Creos",
};

// The stations of ods121 that are not in Belgium, with the operator of their country. ALEGR and NEMO
// are the far ends of the two HVDC links (Oberzier in Germany, Richborough in Great Britain).
const ODS121_FOREIGN_OPERATOR: Record<string, string> = {
  LONNY: "RTE",
  MASTA: "RTE",
  AVELI: "RTE",
  RILND: "TenneT",
  MAASB: "TenneT",
  ALEGR: "Amprion",
  NEMO: "National Grid",
};

// Real 2025/2026 Belgian flagship energy assets missing from the 2022 JRC extract (all real coordinates & MW)
const SUPPLEMENTAL_BE_PLANTS_2026: BelgiumPlant[] = [
  {
    id: "be-offshore-seamade",
    name: "SeaMade Offshore Wind (Mermaid + Seastar)",
    fuel: "Offshore Wind",
    capacity_mw: 487,
    status: "active",
    lat: 51.723,
    lon: 2.742,
    operator: "Otary / Engie / Eneco",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-offshore-norther",
    name: "Norther Offshore Wind Farm",
    fuel: "Offshore Wind",
    capacity_mw: 370,
    status: "active",
    lat: 51.528,
    lon: 3.018,
    operator: "Elicio / Eneco / Diamond",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-offshore-rentel",
    name: "Rentel Offshore Wind Farm",
    fuel: "Offshore Wind",
    capacity_mw: 309,
    status: "active",
    lat: 51.592,
    lon: 2.944,
    operator: "Otary Offshore Energy",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-offshore-northwester2",
    name: "Northwester 2 Offshore Wind",
    fuel: "Offshore Wind",
    capacity_mw: 219,
    status: "active",
    lat: 51.689,
    lon: 2.755,
    operator: "Parkwind / Sumitomo",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-offshore-nobelwind",
    name: "Nobelwind Offshore Wind",
    fuel: "Offshore Wind",
    capacity_mw: 165,
    status: "active",
    lat: 51.662,
    lon: 2.823,
    operator: "Parkwind",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-offshore-pe-island",
    name: "Princess Elisabeth Energy Island (3.5 GW Hub)",
    fuel: "Offshore Wind",
    capacity_mw: 3500,
    status: "under_construction",
    lat: 51.545,
    lon: 2.47,
    operator: "Elia Transmission Belgium",
    grid_level: "Offshore HVDC/AC",
  },
  {
    id: "be-ccgt-flemalle",
    name: "Flémalle CCGT (CRM New Build)",
    fuel: "Gas",
    capacity_mw: 875,
    status: "active",
    lat: 50.594,
    lon: 5.457,
    operator: "Engie Electrabel",
    grid_level: "TSO 380 kV",
  },
  // No Vilvoorde CCGT: Flanders refused its permit (2021 and 2022), and it was not built. Removed 2026-12-10.
  {
    id: "be-bess-ruien",
    name: "Ruien Energy Storage (BESS 25 MW / 100 MWh)",
    fuel: "BESS",
    capacity_mw: 25,
    status: "active",
    lat: 50.779,
    lon: 3.489,
    operator: "Nippon Koei Energy Europe / Aquila Clean Energy",
    grid_level: "TSO 220/150 kV",
  },
  {
    id: "be-bess-bastogne",
    // EStor-Lux: 10 MW / 20 MWh, in operation since December 2021 (was typed as 50 MW / 200 MWh).
    name: "EStor-Lux battery, Bastogne (BESS 10 MW / 20 MWh)",
    fuel: "BESS",
    capacity_mw: 10,
    status: "active",
    lat: 50.004,
    lon: 5.716,
    operator: "EStor-Lux",
    grid_level: "DSO / 70 kV",
  },
];

// Real Belgian DSO (Distribution System Operator) regional service footprints (<70 kV)
const BELGIUM_DSO_ZONES: GeoPolygonFeature[] = [
  {
    type: "Feature",
    id: "dso-fluvius",
    geometry: {
      type: "Polygon",
      coordinates: [[
        [2.56, 51.09], [3.35, 51.35], [4.28, 51.37], [4.95, 51.49], [5.80, 51.18],
        [5.72, 50.76], [5.05, 50.72], [4.48, 50.74], [4.16, 50.75], [3.55, 50.73],
        [2.82, 50.74], [2.56, 51.09],
      ]],
    },
    properties: {
      id: "dso-fluvius",
      name: "Fluvius",
      region: "Flanders",
      voltages: "36 / 15 / 10 / 0.4 kV",
      customers: "3.6M connections",
      color: "#0ea5e9",
      label_lon: 4.35,
      label_lat: 51.12,
    },
  },
  {
    type: "Feature",
    id: "dso-sibelga",
    geometry: {
      type: "Polygon",
      coordinates: [[
        [4.24, 50.89], [4.46, 50.91], [4.48, 50.79], [4.29, 50.77], [4.24, 50.89],
      ]],
    },
    properties: {
      id: "dso-sibelga",
      name: "Sibelga",
      region: "Brussels-Capital",
      voltages: "36 / 11 / 0.4 kV",
      customers: "720k connections",
      color: "#f59e0b",
      label_lon: 4.36,
      label_lat: 50.845,
    },
  },
  {
    type: "Feature",
    id: "dso-ores",
    geometry: {
      type: "Polygon",
      coordinates: [[
        [2.85, 50.74], [3.55, 50.73], [4.16, 50.75], [5.05, 50.72], [5.12, 50.48],
        [5.95, 50.32], [6.12, 50.15], [5.82, 49.55], [5.38, 49.51], [4.86, 49.78],
        [4.42, 49.95], [4.14, 50.00], [3.65, 50.32], [2.85, 50.74],
      ]],
    },
    properties: {
      id: "dso-ores",
      name: "ORES",
      region: "Wallonia (75% municipalities)",
      voltages: "15 / 11 / 0.4 kV",
      customers: "1.35M connections",
      color: "#10b981",
      label_lon: 4.78,
      label_lat: 50.25,
    },
  },
  {
    type: "Feature",
    id: "dso-resa",
    geometry: {
      type: "Polygon",
      coordinates: [[
        [5.12, 50.72], [5.85, 50.76], [6.36, 50.45], [5.95, 50.32], [5.28, 50.45], [5.12, 50.72],
      ]],
    },
    properties: {
      id: "dso-resa",
      name: "RESA",
      region: "Liège Province",
      voltages: "15 / 6.3 / 0.4 kV",
      customers: "450k connections",
      color: "#8b5cf6",
      label_lon: 5.65,
      label_lat: 50.58,
    },
  },
  {
    type: "Feature",
    id: "dso-aieg",
    geometry: {
      type: "Polygon",
      coordinates: [[
        [4.98, 50.56], [5.28, 50.56], [5.28, 50.42], [4.98, 50.42], [4.98, 50.56],
      ]],
    },
    properties: {
      id: "dso-aieg",
      name: "AIEG",
      region: "Andenne / Huy (Meuse)",
      voltages: "15 / 0.4 kV",
      customers: "28k connections",
      color: "#ec4899",
      label_lon: 5.13,
      label_lat: 50.49,
    },
  },
];

function normalizeFuel(rawFuel: string, name: string): BelgiumPlant["fuel"] {
  const f = rawFuel.toLowerCase();
  const n = name.toLowerCase();
  if (f.includes("nuclear")) return "Nuclear";
  if (f.includes("wind")) {
    if (n.includes("thornton") || n.includes("belwind") || n.includes("northwind") || n.includes("sea")) {
      return "Offshore Wind";
    }
    return "Wind";
  }
  if (f.includes("hydro")) return "Hydro";
  if (f.includes("gas")) return "Gas";
  if (f.includes("solar")) return "Solar";
  if (f.includes("biomass")) return "Biomass";
  return "Other";
}

function loadBelgiumGrid(): BelgiumGridPayload {
  if (cached) return cached;

  const gridRaw = gridJson as unknown as {
    dataset: string;
    license: string;
    attribution: string;
    as_of: string;
    buses: RawBus[];
    lines: RawLine[];
    links: RawLink[];
  };
  const plantsRaw = plantsJson as unknown as {
    plants?: RawPlant[];
  };
  const ods121Raw = ods121Json as unknown as { substations: RawOds121[] };

  const allBuses = new Map<number, RawBus>(gridRaw.buses.map((b) => [b.id, b]));
  const beBusIds = new Set<number>(
    gridRaw.buses.filter((b) => b.country === "BE").map((b) => b.id),
  );

  const lineFeatures: GeoLineFeature[] = [];
  let activeCount = 0;
  let inactiveCount = 0;
  let hvdcCount = 0;

  for (const l of gridRaw.lines) {
    if (!beBusIds.has(l.b0) && !beBusIds.has(l.b1)) continue;
    const b0 = allBuses.get(l.b0);
    const b1 = allBuses.get(l.b1);
    const n0 = b0?.name ?? `Bus ${l.b0}`;
    const n1 = b1?.name ?? `Bus ${l.b1}`;
    const isUnderConstruction = Boolean(l.uc);
    const status = isUnderConstruction ? "under_construction" : "active";
    // Elia is the only operator of the 380 and 220 kV grid in Belgium. A line that leaves Belgium
    // also has the operator of the other country.
    const abroad = [b0, b1].find((b) => b !== undefined && b.country !== "BE");
    const neighbour = abroad ? NEIGHBOUR_TSO[abroad.country] : undefined;
    if (status === "active") activeCount += 1;
    else inactiveCount += 1;

    lineFeatures.push({
      type: "Feature",
      id: l.id,
      geometry: { type: "LineString", coordinates: l.coords },
      properties: {
        id: l.id,
        name: `${n0} — ${n1}`,
        b0: l.b0,
        b1: l.b1,
        kv: l.kv,
        circuits: l.circuits ?? 1,
        km: l.km ?? 0,
        tie: Boolean(l.tie),
        uc: isUnderConstruction,
        operator: neighbour ? `Elia / ${neighbour}` : "Elia",
        kind: l.kv >= 380 ? "ac_380" : "ac_220",
        base_status: status,
      },
    });
  }

  for (const lk of gridRaw.links) {
    if (!beBusIds.has(lk.b0) && !beBusIds.has(lk.b1)) continue;
    hvdcCount += 1;
    const b0 = allBuses.get(lk.b0);
    const b1 = allBuses.get(lk.b1);
    const label =
      lk.id === 14801
        ? "ALEGrO HVDC (Angleur BE — Weisweiler DE)"
        : lk.id === 12727
          ? "Nemo Link HVDC (Herdersbrug BE — Richborough GB)"
          : lk.name || `${b0?.name ?? lk.b0} — ${b1?.name ?? lk.b1}`;
    const status = lk.uc ? "under_construction" : "active";
    if (status === "active") activeCount += 1;
    else inactiveCount += 1;

    lineFeatures.push({
      type: "Feature",
      id: lk.id,
      geometry: { type: "LineString", coordinates: lk.coords },
      properties: {
        id: lk.id,
        name: label,
        b0: lk.b0,
        b1: lk.b1,
        // The DC voltage: ALEGrO 320 kV, Nemo Link 400 kV (the values of Elia Open Data ods203).
        kv: lk.id === 14801 ? 320 : 400,
        circuits: 1,
        km: lk.km ?? 0,
        tie: true,
        uc: Boolean(lk.uc),
        operator: lk.id === 14801 ? "Elia / Amprion" : "Elia / National Grid",
        kind: "hvdc",
        base_status: status,
      },
    });
  }

  // Merge GridKit Belgian buses + official Elia ods121 substations/interconnections
  const substationFeatures: GeoPointFeature[] = gridRaw.buses
    .filter((b) => b.country === "BE" && b.symbol !== "joint")
    .map((b) => ({
      type: "Feature",
      id: b.id,
      geometry: { type: "Point", coordinates: [b.lon, b.lat] },
      properties: {
        id: b.id,
        name: b.name ?? `Substation ${b.id}`,
        kv: b.kv,
        symbol: b.symbol ?? "Substation",
        operator: "Elia",
        uc: Boolean(b.uc),
        status: b.uc ? "inactive" : "active",
        source: "ENTSO-E / GridKit",
      },
    }));

  const ods121Count = ods121Raw?.substations?.length ?? 0;
  for (const s of ods121Raw?.substations ?? []) {
    // ods121 marks 11 rows "Fake point". 7 of them are points of a line of Elia's grid drawing: their
    // id is the code of the line (for example COURC-GRAMM) and their place is a round number, so they
    // are not stations and they stay off the map (user review, 2026-12-10). The 4 others have the name
    // of a real station (Verbrande Brug, Rodenhuize, Lint, Drogenbos) and stay.
    const helperPoint = s.type === "Fake point";
    if (helperPoint && s.id.includes("-")) continue;
    // Only append ods121 points that aren't already within ~2 km of an existing GridKit bus
    const nearExisting = substationFeatures.some((f) => {
      const [lon, lat] = f.geometry.coordinates;
      return Math.abs(lon - s.lon) < 0.025 && Math.abs(lat - s.lat) < 0.018;
    });
    if (nearExisting) continue;
    substationFeatures.push({
      type: "Feature",
      id: `ods121-${s.id}`,
      geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      properties: {
        id: `ods121-${s.id}`,
        name: s.name,
        // ods121 has no voltage. Each of its 27 rows "Stations" has 380 kV records in Elia's
        // unavailability data (ods203, checked 2026-12-10). The named helper points have no record
        // there: they are nodes of the same 380 kV drawing.
        kv: 380,
        symbol: helperPoint ? "Station" : s.type,
        operator: ODS121_FOREIGN_OPERATOR[s.id] ?? "Elia",
        uc: false,
        status: "active",
        source: "Elia Open Data ods121",
      },
    });
  }

  // Normalize JRC Belgian plants with accurate 2025/2026 active/decommissioning status
  const basePlants: BelgiumPlant[] = (plantsRaw.plants ?? [])
    .filter((p) => p.country === "BE")
    .map((p) => {
      const upper = p.name.toUpperCase();
      const fuel = normalizeFuel(p.fuel, p.name);
      let status: PlantStatus = "active";
      let capacity = Math.round(p.capacity_mw ?? 0);
      let operator = p.owner || "Owner N/A";

      // Reflect real 2025/2026 Belgian nuclear extension & coal/unit retirements
      if (upper.includes("DOEL 4")) {
        capacity = 1039;
        operator = "Engie Electrabel / BE State (Extended 2035)";
      } else if (upper.includes("TIHANGE 3")) {
        capacity = 1038;
        operator = "Engie Electrabel / BE State (Extended 2035)";
      } else if (upper.includes("TIHANGE 1") || upper.includes("LANGERLO 1")) {
        status = "decommissioning";
        operator = upper.includes("TIHANGE") ? "Engie (Decommissioning)" : "Retired Coal Site";
      } else if (upper.includes("DROGENBOS")) {
        operator = "Engie Electrabel";
      } else if (upper.includes("COO")) {
        operator = "Engie Electrabel (Pumped Hydro)";
      }

      const gridLevel: BelgiumPlant["grid_level"] =
        fuel === "Offshore Wind"
          ? "Offshore HVDC/AC"
          : capacity >= 350 || fuel === "Nuclear" || fuel === "Hydro"
            ? "TSO 380 kV"
            : capacity >= 100
              ? "TSO 220/150 kV"
              : "DSO / 70 kV";

      return {
        id: p.id,
        name: p.name,
        fuel,
        capacity_mw: capacity,
        status,
        lat: p.lat,
        lon: p.lon,
        operator,
        grid_level: gridLevel,
      };
    });

  const allPlants = [...basePlants, ...SUPPLEMENTAL_BE_PLANTS_2026].sort(
    (a, b) => b.capacity_mw - a.capacity_mw,
  );

  const activePlants = allPlants.filter((p) => p.status === "active");
  const offshoreWindMw = activePlants
    .filter((p) => p.fuel === "Offshore Wind")
    .reduce((acc, p) => acc + p.capacity_mw, 0);
  const nuclearActiveMw = activePlants
    .filter((p) => p.fuel === "Nuclear")
    .reduce((acc, p) => acc + p.capacity_mw, 0);

  cached = {
    dataset: "Elia ods121 + ENTSO-E/GridKit + OpenInfraMap OSM Power + 2026 BE Fleet",
    license: gridRaw.license,
    attribution: `${gridRaw.attribution}; Elia Open Data (ods121); © OpenStreetMap / OpenInfraMap`,
    as_of: "2026-04",
    summary: {
      active_lines: activeCount,
      inactive_lines: inactiveCount,
      hvdc_links: hvdcCount,
      substations: substationFeatures.length,
      elia_ods121_nodes: ods121Count,
      plants: allPlants.length,
      active_plants: activePlants.length,
      offshore_wind_mw: offshoreWindMw,
      nuclear_active_mw: nuclearActiveMw,
      total_plant_mw: activePlants.reduce((acc, p) => acc + p.capacity_mw, 0),
      dso_operators: BELGIUM_DSO_ZONES.length,
    },
    lines: { type: "FeatureCollection", features: lineFeatures },
    substations: { type: "FeatureCollection", features: substationFeatures },
    dsoZones: { type: "FeatureCollection", features: BELGIUM_DSO_ZONES },
    plants: allPlants,
  };

  return cached;
}

export async function GET() {
  try {
    return NextResponse.json(loadBelgiumGrid(), {
      headers: { "Cache-Control": "public, max-age=300" },
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load Belgium grid data" },
      { status: 500 },
    );
  }
}
