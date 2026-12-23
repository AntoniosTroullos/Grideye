// GET /api/grid/model: the lines of the engine's grid model
// (`ptdf-gridkit-v1`: the GridKit extract of the ENTSO-E map, 220-380 kV, CC BY 4.0), for a simulation
// on the live map. The engine calculates a scenario on this grid, and gives the flow of each line by
// its id (`POST /v1/scenario/flows`). So a simulation draws this grid, not the OpenStreetMap grid of the
// other map layers: the two have different paths and ids outside Belgium. Reference data, not live data.
import type { ModelGrid, ModelGridLine } from "@grideye/shared";
import { NextResponse } from "next/server";
import gridJson from "@/data/grid.json";
import areaJson from "../../../../scripts/fifty-hertz-area.json";

type RawBus = {
  id: number;
  name?: string | null;
  country: string | null;
  lat: number;
  lon: number;
};
type RawLine = {
  id: number;
  b0: number;
  b1: number;
  kv: number;
  circuits?: number;
  km?: number;
  uc?: boolean;
  coords: [number, number][];
};
type Ring = [number, number][];

/** Great Britain is another synchronous area: the load flow does not have its lines. */
const NOT_IN_MODEL = new Set(["GB"]);

function inRing(lon: number, lat: number, ring: Ring): boolean {
  let inside = false;
  for (let i = 0; i < ring.length - 1; i++) {
    const [x1, y1] = ring[i]!;
    const [x2, y2] = ring[i + 1]!;
    if (y1 > lat !== y2 > lat && lon < ((x2 - x1) * (lat - y1)) / (y2 - y1 + 1e-12) + x1) {
      inside = !inside;
    }
  }
  return inside;
}

/** True: the point is in a state of the 50Hertz control area (the rule of build-grid-layers.mjs). */
function inFiftyHertz(lon: number, lat: number): boolean {
  return (areaJson.polygons as unknown as Ring[][]).some(
    ([outer, ...holes]) =>
      outer !== undefined &&
      inRing(lon, lat, outer) &&
      !holes.some((hole) => inRing(lon, lat, hole)),
  );
}

const round = (value: number) => Math.round(value * 1000) / 1000;
const far = (a: [number, number], b: RawBus) => (a[0] - b.lon) ** 2 + (a[1] - b.lat) ** 2;

let cached: ModelGrid | null = null;

function loadModelGrid(): ModelGrid {
  if (cached) return cached;
  const grid = gridJson as unknown as {
    dataset: string;
    attribution: string;
    as_of: string;
    buses: RawBus[];
    lines: RawLine[];
  };
  const buses = new Map(grid.buses.map((bus) => [bus.id, bus]));
  const inGroup = (bus: RawBus) =>
    bus.country === "BE" || (bus.country === "DE" && inFiftyHertz(bus.lon, bus.lat));

  const lines: ModelGridLine[] = [];
  for (const line of grid.lines) {
    const a = buses.get(line.b0);
    const b = buses.get(line.b1);
    if (!a || !b || line.uc || line.coords.length < 2) continue;
    if (!a.country || !b.country || NOT_IN_MODEL.has(a.country) || NOT_IN_MODEL.has(b.country)) {
      continue;
    }
    // The path of a line in the file starts at either of its buses. A flow is positive from the first
    // bus to the second bus, so the path here always starts at the first bus.
    const first = line.coords[0]!;
    const path = far(first, a) <= far(first, b) ? line.coords : [...line.coords].reverse();
    lines.push({
      id: line.id,
      from: line.b0,
      to: line.b1,
      name: `${a.name ?? "Substation"} - ${b.name ?? "Substation"}`,
      kv: line.kv,
      circuits: line.circuits ?? 1,
      km: line.km ?? 0,
      group: inGroup(a) || inGroup(b),
      countries: [...new Set([a.country, b.country])].sort(),
      coords: path.map(([lon, lat]) => [round(lon), round(lat)] as [number, number]),
    });
  }
  cached = { dataset: grid.dataset, attribution: grid.attribution, asOf: grid.as_of, lines };
  return cached;
}

export function GET() {
  try {
    return NextResponse.json(loadModelGrid(), {
      headers: { "Cache-Control": "public, max-age=3600" },
    });
  } catch (error) {
    console.error(
      JSON.stringify({
        level: "error",
        service: "web",
        route: "GET /api/grid/model",
        msg: "the grid model did not load",
        error: error instanceof Error ? error.message : String(error),
      }),
    );
    return NextResponse.json({ error: "The grid model is not available now." }, { status: 500 });
  }
}
