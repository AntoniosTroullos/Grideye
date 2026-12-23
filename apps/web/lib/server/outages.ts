// The outages on the live map (`outage-layer-v2`). The API gives the stored ENTSO-E outages that cover
// this moment (GET /v1/ui/outages). This module finds the place of each one (`outage-match-v2`) on the
// plant layer of the map and the stations of Elia Open Data. The units of one place (a plant, the line
// between two stations, or the transformers of a station) are one item. A line across a border has a
// notice from each of its two operators: it is one item. For each unit, the notice that takes away the
// most MW counts; with the same MW (or none), the notice of Elia counts, then the notice with the later
// end. Code calculates every MW value.
import "server-only";
import { readFile } from "node:fs/promises";
import path from "node:path";
import {
  ELIA_OUTAGE_SOURCE,
  ENTSOE_OUTAGE_SOURCE,
  matchOutagePlace,
  OUTAGE_LAYER_VERSION,
  type OutageMapItem,
  type OutageMapResponse,
  type OutagePlant,
  type OutageUnit,
  outageAssetOfPsrType,
  outageMapResponseSchema,
  outagePlantsFromLayer,
} from "@grideye/shared";
import { z } from "zod";
import stationsJson from "@/data/elia-substations-ods121.json";
import { readUi } from "./api";

/** The name of each source in the attribution of the map and in the panel of an outage. */
const SOURCE_NAMES: Record<string, { name: string; attribution: string }> = {
  [ENTSOE_OUTAGE_SOURCE]: { name: "ENTSO-E", attribution: "ENTSO-E Transparency Platform" },
  [ELIA_OUTAGE_SOURCE]: { name: "Elia Open Data", attribution: "Elia Open Data" },
};

/** The fuel group of the map's plant colours (europe-grid-layers.tsx) for a fuel of ENTSO-E. */
const MAP_FUEL: Record<string, string> = {
  storage_discharge: "storage",
  storage_charge: "storage",
  wind: "wind_offshore",
};

/** Nominal MW minus the lowest available MW, or null when ENTSO-E gives no MW. */
function unavailableMw(nominal: number | null, minAvailable: number | null): number | null {
  if (nominal === null || minAvailable === null) return null;
  return Math.max(0, nominal - minAvailable);
}

/**
 * True when the notice `a` counts for a unit and not the notice `b`: more unavailable MW; then the
 * notice of Elia (the operator of the grid element says it, not the operator at the other end of a
 * line); then the later end.
 */
function counts(
  a: { unit: OutageUnit; source: string },
  b: { unit: OutageUnit; source: string },
): boolean {
  const mw = (a.unit.unavailableMw ?? -1) - (b.unit.unavailableMw ?? -1);
  if (mw !== 0) return mw > 0;
  const elia = Number(a.source === ELIA_OUTAGE_SOURCE) - Number(b.source === ELIA_OUTAGE_SOURCE);
  if (elia !== 0) return elia > 0;
  return a.unit.endAt > b.unit.endAt;
}

const time = z.iso.datetime({ offset: true });
const storedOutagesSchema = z.object({
  at: time,
  sources: z.array(z.object({ id: z.string(), asOf: time.nullable(), live: z.boolean() })),
  rows: z.array(
    z.object({
      kind: z.string(),
      outageType: z.string(),
      zone: z.string(),
      assetName: z.string(),
      assetEic: z.string().nullable(),
      psrType: z.string().nullable(),
      fuel: z.string().nullable(),
      locationText: z.string().nullable(),
      nominalMw: z.number().nullable(),
      minAvailableMw: z.number().nullable(),
      startAt: time,
      endAt: time,
      reasonText: z.string().nullable(),
      source: z.string(),
    }),
  ),
});

const stations = stationsJson.substations.map(({ name, lon, lat }) => ({ name, lon, lat }));

let plantLayer: Promise<OutagePlant[]> | null = null;

/** The plants of the map layer (public/grid/plants.geojson), read one time. */
function loadPlants(): Promise<OutagePlant[]> {
  plantLayer ??= readFile(path.join(process.cwd(), "public/grid/plants.geojson"), "utf8").then(
    (text) => outagePlantsFromLayer(JSON.parse(text)),
  );
  // A failed read must not stay: the next request tries again.
  plantLayer.catch(() => {
    plantLayer = null;
  });
  return plantLayer;
}

export async function listMapOutages(): Promise<OutageMapResponse> {
  const [answer, plants] = await Promise.all([
    readUi("outages", storedOutagesSchema),
    loadPlants(),
  ]);
  const { rows } = answer;
  const sources = answer.sources.map((source) => ({
    id: source.id,
    name: SOURCE_NAMES[source.id]?.name ?? source.id,
    asOf: source.asOf,
    dataOrigin: source.live ? ("live" as const) : ("reference" as const),
  }));
  const newest = sources
    .flatMap((source) => (source.asOf ? [source.asOf] : []))
    .sort()
    .at(-1);

  // One item for each place; in it, one unit for each asset, with its notice of the most MW.
  const places = new Map<
    string,
    {
      item: Omit<OutageMapItem, "units" | "unavailableMw" | "forced" | "sources">;
      units: Map<string, { unit: OutageUnit; source: string }>;
      sources: Set<string>;
    }
  >();
  let unplaced = 0;
  for (const row of rows) {
    const kind = row.kind === "transmission" ? "transmission" : "generation";
    const place = matchOutagePlace(
      { ...row, asset: outageAssetOfPsrType(row.psrType) },
      plants,
      stations,
    );
    if (place.method === "none") {
      unplaced++;
      continue;
    }
    const { geometry, method, matched } = place;
    const asset =
      kind === "generation"
        ? "plant"
        : geometry.type === "LineString"
          ? "line"
          : row.psrType === "B24"
            ? "transformer"
            : "station";
    // A line is the same line from each of its ends, and in the notices of each of its two operators.
    const id =
      asset === "line"
        ? `line:${[...matched].sort().join("|")}`
        : `${asset}:${row.zone}:${matched.join("|")}`;
    let entry = places.get(id);
    if (!entry) {
      entry = {
        item: {
          id,
          name: matched.join(" – "),
          country: row.zone,
          kind,
          asset,
          fuel: kind === "transmission" || !row.fuel ? null : (MAP_FUEL[row.fuel] ?? row.fuel),
          geometry,
          match: { method, matched },
        },
        units: new Map(),
        sources: new Set(),
      };
      places.set(id, entry);
    }
    entry.sources.add(row.source);
    const unit: OutageUnit = {
      name: row.assetName,
      outageType: row.outageType === "forced" ? "forced" : "planned",
      unavailableMw: unavailableMw(row.nominalMw, row.minAvailableMw),
      nominalMw: row.nominalMw,
      startAt: row.startAt,
      endAt: row.endAt,
      reason: row.reasonText,
    };
    const unitKey = row.assetEic ?? row.assetName;
    const before = entry.units.get(unitKey);
    if (!before || counts({ unit, source: row.source }, before)) {
      entry.units.set(unitKey, { unit, source: row.source });
    }
  }

  const items: OutageMapItem[] = [...places.values()].map(({ item, units, sources: from }) => {
    const list = [...units.values()]
      .map((entry) => entry.unit)
      .sort(
        (a, b) => (b.unavailableMw ?? -1) - (a.unavailableMw ?? -1) || a.name.localeCompare(b.name),
      );
    const known = list.flatMap((unit) => (unit.unavailableMw === null ? [] : [unit.unavailableMw]));
    return {
      ...item,
      forced: list.some((unit) => unit.outageType === "forced"),
      unavailableMw: known.length > 0 ? known.reduce((sum, mw) => sum + mw, 0) : null,
      units: list,
      sources: [...from].sort(),
    };
  });
  // The largest first, so that the map draws the small rings above the large ones.
  items.sort((a, b) => (b.unavailableMw ?? -1) - (a.unavailableMw ?? -1));

  return outageMapResponseSchema.parse({
    version: OUTAGE_LAYER_VERSION,
    at: answer.at,
    asOf: newest ?? null,
    dataOrigin: sources.some((source) => source.dataOrigin === "live") ? "live" : "reference",
    attribution: `Outages: ${sources.map((source) => SOURCE_NAMES[source.id]?.attribution ?? source.name).join(", ") || "none stored"}`,
    sources,
    items,
    unplaced,
  });
}
