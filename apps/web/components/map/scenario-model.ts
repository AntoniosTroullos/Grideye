// A simulation on the live map. The map plays one stored engine run
// in the API as a playback with chapters, in the order of the real time scales of the result:
//   before     the base case of the load flow
//   event      the asset fails
//   frequency  the first 15 minutes: the frequency curve of the engine (`freq-timeline-v1`), if any
//   flows      the new steady state after the reserves: the risk case of the load flow
//   market     the hours of the scenario: the zonal market model (`zonal-pypsa-v1`), if it is stored
//   result     the result with the ranked actions
// This module turns the run, its flow field (`flow-field-v2`: the flow of every line), the grid model and
// the market model into what the map and the panel draw. Every grid number comes from the engine. This
// module calculates no grid value: it picks the lines to show, finds the points for the marks, puts the
// hourly border flows of a zone together, and writes the sentences. Without a flow field (an older
// engine, or the engine is down) it shows the lines of the stored run only.
// v4 (user request, 2026-12-10): the stages "SIGNALS", "ESCALATION" and "ACTION" are removed. They came
// from the demo stories, had no data, and the choice of an action changed nothing on the grid.
import type { LineFlow, ScenarioRunResponse } from "@grideye/engine-client";
import type {
  FlowLineState,
  MapFlowField,
  MapFlowFieldAnswer,
  MapScenarioDetail,
  ModelGrid,
} from "@grideye/shared";
import type { ZonalRunAnswer } from "@/lib/queries/scenarios";
import { CENTRAL_EUROPE_BOUNDS } from "./config";
import { countryName, formatEur, formatMw, formatPct, plural } from "./scenario-format";

export const MAP_SCENARIO_VERSION = "map-scenario-v4";

// ─── Display rules (not grid values) ────────────────────────────────────────────────────────────

/**
 * The lines that the map draws strong, with a moving flow: each line that the engine marks (out, new
 * overload, new N-1 watch line, derated), and the lines whose flow changes the most. A line is in when
 * its change is at least STORY_MIN_MW and at least STORY_MIN_SHARE of the largest change of the run.
 */
const STORY_MIN_MW = 30;
const STORY_MIN_SHARE = 0.12;
const STORY_MAX_LINES = 60;
/** The view of the new flows keeps the lines with at least this share of the largest change in view. */
const REACH_MIN_SHARE = 0.3;
/** The lines with a label on the map. */
const LABEL_MAX_LINES = 3;
/** The plants with a label on the map. */
const LABEL_MAX_PLANTS = 3;

/** The length of each chapter of the playback, in ms. */
const CHAPTER_MS = {
  before: 2600,
  event: 2800,
  frequency: 6500,
  flows: 6000,
  result: 2400,
} as const;
/** The market chapter: this time for each hour, inside the two limits. */
const MARKET_MS = { hour: 90, min: 7000, max: 14000 } as const;
/** The first part of the flows chapter: the lines go from their base loading to their risk loading. */
export const FLOW_TWEEN_MS = 2200;
/** The plants that replace the lost power come in after the lines. */
export const PLANT_ENTER_MS = 2600;

type Point = [number, number];
/** [west, south, east, north] */
export type Bounds = [number, number, number, number];

/** A point for the name of a country or a market zone: a place for a label, not a grid value. */
const COUNTRY_POINT: Record<string, Point> = {
  BE: [4.55, 50.7],
  NL: [5.55, 52.25],
  DE: [10.1, 51.1],
  FR: [2.7, 47.6],
  LU: [6.13, 49.77],
  GB: [-0.9, 52.0],
  PL: [19.3, 52.1],
  CZ: [15.3, 49.8],
  AT: [14.1, 47.6],
  CH: [8.2, 46.8],
  DK: [9.3, 56.0],
};
/** The middle of the grid model, for a scenario with no place of its own. */
const AREA_POINT: Point = [9.0, 51.0];
const COUNTRY_BOUNDS: Record<string, Bounds> = {
  BE: [2.45, 49.45, 6.45, 51.55],
  DE: [5.8, 47.2, 15.1, 55.0],
  NL: [3.3, 50.7, 7.3, 53.6],
  FR: [-4.8, 42.3, 8.3, 51.1],
  LU: [5.7, 49.4, 6.6, 50.2],
};
/** The view of the market chapter: the four zones of the model and Great Britain. */
const MARKET_BOUNDS: Bounds = [-2.6, 46.4, 12.2, 53.6];

// ─── Types ──────────────────────────────────────────────────────────────────────────────────────

export type ChapterId = "before" | "event" | "frequency" | "flows" | "market" | "result";

export type Chapter = {
  id: ChapterId;
  /** The name on the timeline: "Before", "Event", "First 15 minutes", ... */
  label: string;
  /** What the chapter is, for the panel: one line under the name. */
  note: string;
  start: number;
  duration: number;
};

/** One line of the grid model with its flow in the two cases of the engine. */
export type SimLine = {
  /** The id and the two buses of the line: the id alone is not unique in the grid file. */
  key: string;
  id: number;
  name: string;
  kv: number | null;
  /** MW in the baseline and in the risk case. Positive: along `coords`. */
  baseMw: number;
  riskMw: number;
  /** Loading in % of the rating. */
  basePct: number;
  riskPct: number;
  state: FlowLineState;
  /** True: the map draws the line strong, with a moving flow. */
  story: boolean;
  coords: Point[];
  /** The point at half of the length, for a label. */
  mid: Point;
  /** Km from the asset of the event to `mid`: the order in which the map shows the new state. */
  distKm: number;
};

export type SimAsset = {
  kind: "line" | "substation" | "plant" | "country" | "link" | "site" | "area";
  /** What the kind is in words: "Substation", "Line", "Generation in a country". */
  kindLabel: string;
  name: string;
  /** What the event does to it, from the engine result: "6 lines open", "1,000 MW lost". */
  what: string;
  /** Its state before the event: "In service", "Not connected". */
  idle: string;
  point: Point;
};

export type SimCutOff = {
  id: number;
  name: string;
  point: Point;
  lost: boolean;
  cutMw: number;
  backfedMw: number;
  unservedMw: number;
};

export type SimPlant = {
  name: string;
  fuel: string;
  country: string;
  point: Point;
  /** False: units of the 2026 fleet that the plant list does not name. No place, no mark. */
  placed: boolean;
  capacityMw: number;
  /** The nominal power of the plant: the upper limit of its output. Null for an older field. */
  nominalMw: number | null;
  baseMw: number;
  riskMw: number;
  deltaMw: number;
  lost: boolean;
  labelled: boolean;
};

export type MarketZone = {
  zone: string;
  point: Point;
  /** EUR/MWh for each hour. Null: the model has no price for the zone (Great Britain). */
  basePrice: number[] | null;
  riskPrice: number[] | null;
  /** MW that the zone takes from its neighbours for each hour (negative: it exports). */
  baseImport: number[];
  riskImport: number[];
  riskUnserved: number[] | null;
};

export type MarketLink = {
  key: string;
  label: string;
  from: string;
  to: string;
  a: Point;
  b: Point;
  capacityMw: number;
  /** MW for each hour. Positive: from `from` to `to`. */
  base: number[];
  risk: number[];
};

export type MarketModel = {
  hours: number;
  /** UTC start of each hour (ISO). Empty: the model has no clock times. */
  times: string[];
  zones: MarketZone[];
  links: MarketLink[];
  headline: string;
  modelVersion: string;
  weather: string | null;
  systemCostChangeEur: number;
  unservedMwh: number;
  changes: { zone: string; priceChange: number; importChangeMwh: number; unservedMwh: number }[];
};

type LineFeature = {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: Point[] };
  properties: Record<string, string | number | boolean | null>;
};
type PointFeature = {
  type: "Feature";
  geometry: { type: "Point"; coordinates: Point };
  properties: Record<string, string | number | boolean | null>;
};
export type LineCollection = { type: "FeatureCollection"; features: LineFeature[] };
export type PointCollection = { type: "FeatureCollection"; features: PointFeature[] };

export type SimulationScenario = {
  /** The run id of the engine result. */
  id: string;
  title: string;
  typeLabel: string;
  headline: string;
  finishedAt: string;
  result: ScenarioRunResponse;
  /** The flow of every line, or null: the map shows the lines of the stored run only. */
  field: MapFlowField | null;
  fieldReason: string | null;
  /** True: the map draws the full grid model with the flow field, in place of its own grid layers. */
  fullGrid: boolean;
  /** The engine version of the flow field when it is not the version of the stored run, else null. */
  fieldEngine: string | null;
  market: MarketModel | null;
  /** True: the market model of the run is not ready. Its chapter comes when it is. */
  marketPending: boolean;
  /** Km from the asset to the story line that is the most far: the end of the wave of new flows. */
  reachKm: number;
  chapters: Chapter[];
  duration: number;
  asset: SimAsset;
  lines: SimLine[];
  /** The lines of the story, the strongest first: marked lines, then the largest changes. */
  story: SimLine[];
  labelled: SimLine[];
  cutOff: SimCutOff[];
  plants: SimPlant[];
  sites: { name: string; point: Point; mw: number; substation: string }[];
  /** The path of a lost HVDC link, or null. */
  lostLink: Point[] | null;
  counts: {
    linesOut: number;
    newOverloads: number;
    newWatch: number;
    derated: number;
    cutOffMw: number;
    backfedMw: number;
    unservedMw: number;
    cutOffSubstations: number;
  };
  /**
   * The same two counts in the stored run. They can differ from `counts` when the flow field comes from
   * a newer engine than the run (`fieldEngine`): the result chapter shows the stored run, as its
   * headline, its costs and its actions do. `newWatch` is null for a run of an engine before 0.6.0.
   */
  stored: { newOverloads: number; newWatch: number | null };
  bounds: { focus: Bounds; reach: Bounds; market: Bounds };
  geo: {
    /** Every line that the map draws, with its flow as properties. */
    grid: LineCollection;
    /** The story lines in the direction of their flow: one copy for each case. */
    flow: LineCollection;
    cutOff: PointCollection;
    plants: PointCollection;
  };
};

// ─── Geometry helpers ───────────────────────────────────────────────────────────────────────────

/** The point at half of the length of a path. */
function midpoint(coords: Point[]): Point {
  if (coords.length === 1) return coords[0]!;
  const lengths: number[] = [];
  let total = 0;
  for (let i = 1; i < coords.length; i++) {
    const [x1, y1] = coords[i - 1]!;
    const [x2, y2] = coords[i]!;
    const length = Math.hypot((x2 - x1) * Math.cos((y1 * Math.PI) / 180), y2 - y1);
    lengths.push(length);
    total += length;
  }
  let left = total / 2;
  for (let i = 0; i < lengths.length; i++) {
    const length = lengths[i]!;
    if (left <= length && length > 0) {
      const [x1, y1] = coords[i]!;
      const [x2, y2] = coords[i + 1]!;
      const share = left / length;
      return [x1 + (x2 - x1) * share, y1 + (y2 - y1) * share];
    }
    left -= length;
  }
  return coords[coords.length - 1]!;
}

function boundsOf(points: Point[], fallback: Bounds, minSpan = 0.5): Bounds {
  if (points.length === 0) return fallback;
  let west = Infinity;
  let south = Infinity;
  let east = -Infinity;
  let north = -Infinity;
  for (const [lon, lat] of points) {
    west = Math.min(west, lon);
    east = Math.max(east, lon);
    south = Math.min(south, lat);
    north = Math.max(north, lat);
  }
  // A single point, or a short line: keep a view of some width around it.
  const padLon = Math.max(0, (minSpan * 1.5 - (east - west)) / 2);
  const padLat = Math.max(0, (minSpan - (north - south)) / 2);
  return [west - padLon, south - padLat, east + padLon, north + padLat];
}

const lineKey = (id: number, from: number, to: number) => `${id}:${from}:${to}`;

/** Km between two points (haversine). */
function km(a: Point, b: Point): number {
  const rad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * rad;
  const dLon = (b[0] - a[0]) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

const toPoints = (coords: number[][]): Point[] =>
  coords.filter((c) => c.length >= 2).map((c) => [c[0]!, c[1]!]);

// ─── Lines ──────────────────────────────────────────────────────────────────────────────────────

/** The lines from the flow field and the grid model: every line of the model. */
function linesFromField(field: MapFlowField, grid: ModelGrid): SimLine[] {
  // The id of a line is not unique in the grid file (two lines have the id 5392): the two buses of a
  // line are part of its key.
  const byKey = new Map(grid.lines.map((line) => [lineKey(line.id, line.from, line.to), line]));
  const out: SimLine[] = [];
  const { lines } = field;
  for (let i = 0; i < lines.id.length; i++) {
    const key = lineKey(lines.id[i]!, lines.from_bus[i]!, lines.to_bus[i]!);
    const model = byKey.get(key);
    if (!model) continue;
    out.push({
      key,
      id: model.id,
      name: model.name,
      kv: model.kv,
      baseMw: lines.base_mw[i]!,
      riskMw: lines.risk_mw[i]!,
      basePct: lines.base_loading_pct[i]!,
      riskPct: lines.risk_loading_pct[i]!,
      state: lines.state[i]!,
      story: false,
      coords: model.coords,
      mid: midpoint(model.coords),
      distKm: 0,
    });
  }
  return out;
}

/** The lines of the stored run only: the lines out, the new overloads and the largest changes. */
function linesFromRun(result: ScenarioRunResponse, grid: ModelGrid | undefined): SimLine[] {
  const flow = result.load_flow;
  if (!flow) return [];
  const byKey = new Map(
    (grid?.lines ?? []).map((line) => [lineKey(line.id, line.from, line.to), line]),
  );
  const out = new Map<string, SimLine>();
  const add = (
    ref: {
      id: number;
      name: string;
      kv: number | null;
      countries: string[];
      from_bus: number;
      to_bus: number;
    },
    coords: number[][],
    flowOf: LineFlow | null,
    state: FlowLineState,
  ) => {
    const key = lineKey(ref.id, ref.from_bus, ref.to_bus);
    const known = out.get(key);
    if (known) {
      // A stronger state wins: a line can be in two lists of the result.
      if (state !== "none") known.state = state;
      return;
    }
    const model = byKey.get(key);
    const path = model?.coords ?? toPoints(coords);
    if (path.length < 2) return;
    out.set(key, {
      key,
      id: ref.id,
      name: ref.name,
      kv: ref.kv,
      baseMw: flowOf?.base_mw ?? 0,
      riskMw: state === "out" ? 0 : (flowOf?.risk_mw ?? 0),
      basePct: flowOf?.base_loading_pct ?? 0,
      riskPct: state === "out" ? 0 : (flowOf?.risk_loading_pct ?? 0),
      state,
      story: true,
      coords: path,
      mid: midpoint(path),
      distKm: 0,
    });
  };
  const flows = new Map(
    flow.largest_flow_changes.map((line) => [lineKey(line.id, line.from_bus, line.to_bus), line]),
  );
  for (const branch of flow.open_branches) {
    if (branch.kind === "line") {
      const key = lineKey(branch.id, branch.from_bus, branch.to_bus);
      add(branch, branch.coords, flows.get(key) ?? null, "out");
    }
  }
  for (const line of flow.new_overloads) add(line, line.coords, line, "overload");
  for (const line of flow.n1_watch?.new_lines ?? []) {
    const model = byKey.get(lineKey(line.id, line.from_bus, line.to_bus));
    if (model && line.kind === "line") {
      add(
        line,
        model.coords,
        {
          ...line,
          base_mw: 0,
          risk_mw: 0,
          delta_mw: 0,
          coords: model.coords,
          out_of_service: false,
        },
        "watch",
      );
    }
  }
  for (const line of flow.largest_flow_changes) {
    if (line.kind === "line") add(line, line.coords, line, line.out_of_service ? "out" : "none");
  }
  return [...out.values()];
}

const STATE_RANK: Record<FlowLineState, number> = {
  out: 4,
  overload: 3,
  watch: 2,
  derated: 1,
  none: 0,
};
const shift = (line: SimLine) => Math.abs(line.riskMw - line.baseMw);

/** Marks the story lines, and gives them: the engine states first, then the largest changes. */
function pickStory(lines: SimLine[]): SimLine[] {
  const largest = lines.reduce((max, line) => Math.max(max, shift(line)), 0);
  const floor = Math.max(STORY_MIN_MW, largest * STORY_MIN_SHARE);
  const marked = lines.filter((line) => line.state !== "none");
  const moved = lines
    .filter((line) => line.state === "none" && shift(line) >= floor)
    .sort((a, b) => shift(b) - shift(a))
    .slice(0, Math.max(0, STORY_MAX_LINES - marked.length));
  const story = [...marked, ...moved].sort(
    (a, b) =>
      STATE_RANK[b.state] - STATE_RANK[a.state] || b.riskPct - a.riskPct || shift(b) - shift(a),
  );
  for (const line of story) line.story = true;
  return story;
}

/** The lines with a label: the new overloads, then the new watch lines, then the largest change. */
function pickLabelled(story: SimLine[]): SimLine[] {
  const hot = story
    .filter(
      (line) => line.state === "overload" || line.state === "watch" || line.state === "derated",
    )
    .slice(0, LABEL_MAX_LINES);
  if (hot.length > 0) return hot;
  // The largest change of a line that still carries power: a line that the event leaves without a
  // flow is a fact of the event, not a new path.
  const moved = story
    .filter((line) => line.state === "none" && Math.abs(line.riskMw) >= 1)
    .sort((a, b) => shift(b) - shift(a));
  return moved.slice(0, 1);
}

function lineFeature(line: SimLine): LineFeature {
  return {
    type: "Feature",
    geometry: { type: "LineString", coordinates: line.coords },
    properties: {
      key: line.key,
      id: line.id,
      name: line.name,
      kv: line.kv ?? 380,
      story: line.story,
      state: line.state,
      d: line.distKm,
      base_mw: line.baseMw,
      risk_mw: line.riskMw,
      base_pct: line.basePct,
      risk_pct: line.riskPct,
    },
  };
}

/** A copy of a story line in the direction of its flow in one case. Null: the line has no flow. */
function flowFeature(line: SimLine, which: "base" | "risk"): LineFeature | null {
  const value = which === "base" ? line.baseMw : line.riskMw;
  if (Math.abs(value) < 1 || (which === "risk" && line.state === "out")) return null;
  return {
    type: "Feature",
    geometry: {
      type: "LineString",
      coordinates: value >= 0 ? line.coords : [...line.coords].reverse(),
    },
    properties: {
      key: line.key,
      case: which,
      kv: line.kv ?? 380,
      state: line.state,
      d: line.distKm,
    },
  };
}

// ─── Market ─────────────────────────────────────────────────────────────────────────────────────

function toMarket(zonal: ZonalRunAnswer | undefined): MarketModel | null {
  const result = zonal?.status === "succeeded" ? zonal.result?.result : null;
  if (!result || result.hours < 1) return null;
  const hours = result.hours;
  const whole = (values: number[] | undefined): values is number[] =>
    Array.isArray(values) && values.length === hours;

  const links: MarketLink[] = [];
  for (const risk of result.risk.links) {
    const base = result.baseline.links.find((link) => link.key === risk.key);
    const [from, to] = risk.key.split("-");
    const a = from ? COUNTRY_POINT[from] : undefined;
    const b = to ? COUNTRY_POINT[to] : undefined;
    if (!base || !from || !to || !a || !b) continue;
    if (!whole(base.hourly_flow_mw) || !whole(risk.hourly_flow_mw)) continue;
    links.push({
      key: risk.key,
      label: risk.label,
      from,
      to,
      a,
      b,
      capacityMw: risk.capacity_mw,
      base: base.hourly_flow_mw,
      risk: risk.hourly_flow_mw,
    });
  }
  if (links.length === 0) return null;

  // The MW that a zone takes from its neighbours in one hour: the sum of the flows on its borders.
  const imports = (zone: string, which: "base" | "risk") =>
    Array.from({ length: hours }, (_, hour) =>
      links.reduce((sum, link) => {
        const mw = link[which][hour] ?? 0;
        return sum + (link.to === zone ? mw : link.from === zone ? -mw : 0);
      }, 0),
    );

  const names = new Set(links.flatMap((link) => [link.from, link.to]));
  const zones: MarketZone[] = [];
  for (const zone of names) {
    const point = COUNTRY_POINT[zone];
    if (!point) continue;
    const base = result.baseline.zones.find((z) => z.zone === zone);
    const risk = result.risk.zones.find((z) => z.zone === zone);
    zones.push({
      zone,
      point,
      basePrice: whole(base?.hourly_price_eur_mwh) ? base.hourly_price_eur_mwh : null,
      riskPrice: whole(risk?.hourly_price_eur_mwh) ? risk.hourly_price_eur_mwh : null,
      baseImport: imports(zone, "base"),
      riskImport: imports(zone, "risk"),
      riskUnserved: whole(risk?.hourly_unserved_mw) ? risk.hourly_unserved_mw : null,
    });
  }
  // The zones with a price first, then the others.
  const order = (zone: MarketZone) => (zone.riskPrice ? 0 : 1);
  zones.sort((a, b) => order(a) - order(b) || a.zone.localeCompare(b.zone));

  return {
    hours,
    times: result.hourly_time?.length === hours ? result.hourly_time : [],
    zones,
    links,
    headline: result.headline,
    modelVersion: result.model_version,
    weather: result.weather ?? null,
    systemCostChangeEur: result.system_cost_change_eur,
    unservedMwh: result.unserved_mwh,
    changes: result.changes.map((change) => ({
      zone: change.zone,
      priceChange: change.avg_price_change_eur_mwh,
      importChangeMwh: change.net_import_change_mwh,
      unservedMwh: change.unserved_mwh,
    })),
  };
}

// ─── The asset of the event ─────────────────────────────────────────────────────────────────────

function findAsset(
  result: ScenarioRunResponse,
  field: MapFlowField | null,
  lines: SimLine[],
  story: SimLine[],
): SimAsset {
  const asset = describeAsset(result, field, lines, story);
  const idle =
    asset.kind === "site"
      ? "Not connected"
      : asset.kind === "country"
        ? "All units in service"
        : asset.kind === "area"
          ? "Base case"
          : "In service";
  return { ...asset, idle };
}

function describeAsset(
  result: ScenarioRunResponse,
  field: MapFlowField | null,
  lines: SimLine[],
  story: SimLine[],
): Omit<SimAsset, "idle"> {
  const flow = result.load_flow;
  const spec = result.spec;
  const linesOut = lines.filter((line) => line.state === "out");
  const openText =
    linesOut.length > 0 ? `${linesOut.length} ${plural(linesOut.length, "line")} open` : "";

  if (spec.type === "outage") {
    const p = spec.params;
    if (p.disruption === "line_outage" || p.disruption === "line_derate") {
      const line =
        lines.find((item) => item.id === p.line_id) ??
        linesOut[0] ??
        lines.find((item) => item.state === "derated");
      if (line) {
        const derated = flow?.derated_lines.find((item) => item.id === line.id);
        return {
          kind: "line",
          kindLabel: line.kv ? `Line · ${line.kv} kV` : "Line",
          name: line.name,
          what:
            p.disruption === "line_outage"
              ? "Out of service"
              : derated
                ? `Rating down to ${formatPct(derated.remaining_rating_pct)}`
                : "Rating reduced",
          point: line.mid,
        };
      }
    }
    if (p.disruption === "substation_outage") {
      const lost = flow?.lost_substations[0];
      if (lost) {
        return {
          kind: "substation",
          kindLabel: `Substation · ${lost.kv} kV`,
          name: lost.name,
          what: openText ? `Out of service · ${openText}` : "Out of service",
          point: [lost.lon, lost.lat],
        };
      }
    }
    if (p.disruption === "plant_outage") {
      const plant = field?.plants.find((item) => item.lost);
      if (plant) {
        return {
          kind: "plant",
          kindLabel: `Plant · ${plant.fuel}`,
          name: plant.name,
          what: `${formatMw(plant.base_mw)} lost`,
          point: [plant.lon, plant.lat],
        };
      }
    }
    if (p.disruption === "interconnector_outage") {
      const link = flow?.interconnector_outage;
      const end = field?.lost_link?.landing ?? null;
      const country = link?.countries[0] ?? "";
      if (link) {
        return {
          kind: "link",
          kindLabel: link.kind === "HVDC" ? "HVDC link" : "Border",
          name: link.name,
          what:
            link.kind === "HVDC"
              ? `${formatMw(Math.abs(link.lost_import_mw))} of ${link.lost_import_mw < 0 ? "export" : "import"} lost`
              : openText || "Out of service",
          point: end
            ? [end.lon, end.lat]
            : (linesOut[0]?.mid ?? COUNTRY_POINT[country] ?? AREA_POINT),
        };
      }
    }
    if (p.disruption === "generation_trip" && flow?.generation_trip) {
      const trip = flow.generation_trip;
      return {
        kind: "country",
        kindLabel: "Generation in a country",
        name: countryName(trip.country),
        what: `${formatMw(trip.mw)} of generation lost at once`,
        point: COUNTRY_POINT[trip.country] ?? AREA_POINT,
      };
    }
  }

  const site = result.sites[0];
  if (site) {
    const total = result.sites.reduce((sum, item) => sum + item.mw, 0);
    return {
      kind: "site",
      kindLabel: "New large load",
      name: result.sites.length === 1 ? site.name : `${result.sites.length} sites`,
      what: `${formatMw(total)} connects at ${site.substation}`,
      point: [site.lon, site.lat],
    };
  }

  const plant = field?.plants.find((item) => item.lost);
  if (plant) {
    return {
      kind: "plant",
      kindLabel: `Plant · ${plant.fuel}`,
      name: plant.name,
      what: `${formatMw(plant.base_mw)} lost`,
      point: [plant.lon, plant.lat],
    };
  }
  const first = story[0];
  return {
    kind: "area",
    kindLabel: result.type_label,
    name: flow?.lost_plants[0] ?? "The area of the grid model",
    what: flow?.lost_plants.length
      ? `${flow.lost_plants.length} ${plural(flow.lost_plants.length, "plant")} out of service`
      : "The conditions of the scenario apply to the whole area",
    point: first?.mid ?? AREA_POINT,
  };
}

// ─── The scenario ───────────────────────────────────────────────────────────────────────────────

const hoursText = (hours: number) =>
  hours % 24 === 0 && hours >= 48 ? `${hours / 24} days` : `${hours} ${plural(hours, "hour")}`;

function chaptersOf(result: ScenarioRunResponse, market: MarketModel | null): Chapter[] {
  const flow = result.load_flow;
  const parts: Omit<Chapter, "start">[] = [
    {
      id: "before",
      label: "Before",
      note: "The base case of the model: one average hour, before the event.",
      duration: CHAPTER_MS.before,
    },
    {
      id: "event",
      label: "Event",
      note:
        result.type === "large_load"
          ? "What the scenario adds."
          : result.type === "outage"
            ? "What the scenario takes away."
            : "What the scenario changes.",
      duration: CHAPTER_MS.event,
    },
  ];
  if (flow?.frequency && flow.frequency.timeline.length > 1) {
    parts.push({
      id: "frequency",
      label: "First 15 minutes",
      note: "The frequency of Continental Europe after the loss, as one machine.",
      duration: CHAPTER_MS.frequency,
    });
  }
  if (flow) {
    parts.push({
      id: "flows",
      label: "New flows",
      note: "The steady state after the reserves act: one average hour of the risk case.",
      duration: CHAPTER_MS.flows,
    });
  }
  if (market) {
    parts.push({
      id: "market",
      label: `Next ${hoursText(market.hours)}`,
      note: "The zonal market model, hour by hour: prices and border flows.",
      duration: Math.max(MARKET_MS.min, Math.min(MARKET_MS.max, market.hours * MARKET_MS.hour)),
    });
  }
  parts.push({
    id: "result",
    label: "Result",
    note: "What the engine calculated, and the ranked actions.",
    duration: CHAPTER_MS.result,
  });
  let start = 0;
  return parts.map((part) => {
    const chapter = { ...part, start };
    start += part.duration;
    return chapter;
  });
}

/** The map view of one stored run, with what the engine gave for it. */
export function toSimulationScenario(
  detail: MapScenarioDetail,
  flows: MapFlowFieldAnswer | undefined,
  grid: ModelGrid | undefined,
  zonal: ZonalRunAnswer | undefined,
): SimulationScenario {
  const { run } = detail;
  const result = run.result as ScenarioRunResponse;
  const flow = result.load_flow;
  const field = flows?.field ?? null;
  const fullGrid = field !== null && grid !== undefined;

  const lines = fullGrid ? linesFromField(field, grid) : linesFromRun(result, grid);
  const story = fullGrid
    ? pickStory(lines)
    : [...lines].sort((a, b) => STATE_RANK[b.state] - STATE_RANK[a.state] || shift(b) - shift(a));
  const labelled = pickLabelled(story);
  const market = toMarket(zonal);
  const chapters = chaptersOf(result, market);
  const last = chapters[chapters.length - 1]!;

  const cutOff: SimCutOff[] = field
    ? field.cut_off.map((item) => ({
        id: item.bus_id,
        name: item.name,
        point: [item.lon, item.lat],
        lost: item.lost,
        cutMw: item.cut_mw,
        backfedMw: item.backfed_mw,
        unservedMw: item.unserved_mw,
      }))
    : (flow?.lost_substations ?? []).map((item) => ({
        id: item.bus_id,
        name: item.name,
        point: [item.lon, item.lat],
        lost: true,
        cutMw: 0,
        backfedMw: 0,
        unservedMw: 0,
      }));

  const ranked = [...(field?.plants ?? [])].sort(
    (a, b) => Number(b.lost) - Number(a.lost) || Math.abs(b.delta_mw) - Math.abs(a.delta_mw),
  );
  let placedCount = 0;
  const plants: SimPlant[] = ranked.map((item) => {
    const placed = item.listed !== false;
    if (placed) placedCount += 1;
    return {
      name: item.name,
      fuel: item.fuel,
      country: item.country,
      point: [item.lon, item.lat],
      placed,
      capacityMw: item.capacity_mw,
      nominalMw: item.nominal_mw ?? null,
      baseMw: item.base_mw,
      riskMw: item.risk_mw,
      deltaMw: item.delta_mw,
      lost: item.lost,
      labelled: placed && placedCount <= LABEL_MAX_PLANTS,
    };
  });

  const sites = result.sites.map((site) => ({
    name: site.name,
    point: [site.lon, site.lat] as Point,
    mw: site.mw,
    substation: site.substation,
  }));

  const link = field?.lost_link ?? null;
  const lostLink: Point[] | null =
    link?.kind === "HVDC" && link.landing && link.far
      ? [
          [link.landing.lon, link.landing.lat],
          [link.far.lon, link.far.lat],
        ]
      : null;

  const asset = findAsset(result, field, lines, story);
  const linesOut = lines.filter((line) => line.state === "out");
  for (const line of lines) line.distKm = Math.round(km(asset.point, line.mid));
  const reachKm = story.reduce((max, line) => Math.max(max, line.distKm), 1);

  // The views of the camera. Focus: the asset and what the event takes away. Reach: the lines of the
  // story and the plants with a label.
  const country = asset.kind === "country" ? flow?.generation_trip?.country : undefined;
  const focusPoints: Point[] = [
    asset.point,
    ...linesOut.flatMap((line) => line.coords),
    ...cutOff.filter((item) => item.lost).map((item) => item.point),
    ...sites.map((site) => site.point),
    ...(lostLink ?? []),
  ];
  const focus: Bounds =
    country && COUNTRY_BOUNDS[country]
      ? COUNTRY_BOUNDS[country]
      : asset.kind === "area"
        ? [...CENTRAL_EUROPE_BOUNDS]
        : boundsOf(focusPoints, [...CENTRAL_EUROPE_BOUNDS], 0.9);
  const largest = story.reduce((max, line) => Math.max(max, shift(line)), 0);
  const reachPoints: Point[] = [
    ...story
      .filter((line) => line.state !== "none" || shift(line) >= largest * REACH_MIN_SHARE)
      .flatMap((line) => line.coords),
    ...cutOff.map((item) => item.point),
    ...plants.filter((plant) => plant.labelled).map((plant) => plant.point),
  ];
  const reachBox = boundsOf([...focusPoints, ...reachPoints], focus, 0.9);
  // The reach never goes outside the area of the grid model, and never inside the focus.
  const [cw, cs, ce, cn] = CENTRAL_EUROPE_BOUNDS;
  const reach: Bounds = [
    Math.max(cw, Math.min(reachBox[0], focus[0])),
    Math.max(cs, Math.min(reachBox[1], focus[1])),
    Math.min(ce, Math.max(reachBox[2], focus[2])),
    Math.min(cn, Math.max(reachBox[3], focus[3])),
  ];

  const flowFeatures: LineFeature[] = [];
  for (const line of story) {
    for (const which of ["base", "risk"] as const) {
      const feature = flowFeature(line, which);
      if (feature) flowFeatures.push(feature);
    }
  }

  return {
    id: run.runId,
    title: result.title,
    typeLabel: result.type_label,
    headline: result.headline,
    finishedAt: run.finishedAt,
    result,
    field,
    fieldReason: field ? null : (flows?.reason ?? null),
    fullGrid,
    fieldEngine:
      field && field.engine_version !== result.engine_version ? field.engine_version : null,
    market,
    marketPending: zonal?.status === "running",
    reachKm,
    chapters,
    duration: last.start + last.duration,
    asset,
    lines,
    story,
    labelled,
    cutOff,
    plants,
    sites,
    lostLink,
    counts: {
      linesOut: linesOut.length,
      newOverloads: field?.summary.new_overloads ?? flow?.new_overloads.length ?? 0,
      newWatch: field?.summary.new_watch ?? flow?.n1_watch?.new_lines.length ?? 0,
      derated: flow?.derated_lines.length ?? 0,
      cutOffMw:
        field?.summary.cut_off_mw ?? flow?.unserved_range?.high_mw ?? flow?.unserved_mw ?? 0,
      backfedMw: field?.summary.backfed_mw ?? flow?.unserved_range?.moved_by_backfeed_mw ?? 0,
      unservedMw: flow?.unserved_mw ?? field?.summary.unserved_mw ?? 0,
      cutOffSubstations: flow?.islanded_substations ?? cutOff.length,
    },
    stored: {
      newOverloads: flow?.new_overloads.length ?? 0,
      newWatch: flow?.n1_watch ? flow.n1_watch.new_lines.length : null,
    },
    bounds: {
      focus,
      reach,
      market: market ? MARKET_BOUNDS : [...CENTRAL_EUROPE_BOUNDS],
    },
    geo: {
      grid: { type: "FeatureCollection", features: lines.map(lineFeature) },
      flow: { type: "FeatureCollection", features: flowFeatures },
      cutOff: {
        type: "FeatureCollection",
        features: cutOff.map((item) => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: item.point },
          properties: {
            id: item.id,
            name: item.name,
            lost: item.lost,
            cut_mw: item.cutMw,
            backfed_mw: item.backfedMw,
            unserved_mw: item.unservedMw,
          },
        })),
      },
      plants: {
        type: "FeatureCollection",
        // Only the plants with a place: the rest of the fleet is at the load substations.
        features: plants
          .filter((plant) => plant.placed)
          .map((plant) => ({
            type: "Feature",
            geometry: { type: "Point", coordinates: plant.point },
            properties: {
              name: plant.name,
              fuel: plant.fuel,
              country: plant.country,
              mw: plant.capacityMw,
              nominal_mw: plant.nominalMw,
              base_mw: plant.baseMw,
              risk_mw: plant.riskMw,
              delta_mw: plant.deltaMw,
              lost: plant.lost,
            },
          })),
      },
    },
  };
}

// ─── The playhead ───────────────────────────────────────────────────────────────────────────────

/** The index of the chapter of a time. */
export function chapterIndexAt(chapters: Chapter[], t: number): number {
  for (let i = chapters.length - 1; i >= 0; i--) {
    if (t >= chapters[i]!.start) return i;
  }
  return 0;
}

export function chapterOf(scenario: SimulationScenario, id: ChapterId): Chapter | null {
  return scenario.chapters.find((chapter) => chapter.id === id) ?? null;
}

/**
 * The start of a chapter. For a chapter that the scenario does not have, the start of the next chapter
 * that it has: what belongs to a chapter then shows from there.
 */
export function startOf(scenario: SimulationScenario, id: ChapterId): number {
  const order: ChapterId[] = ["before", "event", "frequency", "flows", "market", "result"];
  for (const next of order.slice(order.indexOf(id))) {
    const chapter = chapterOf(scenario, next);
    if (chapter) return chapter.start;
  }
  return scenario.duration;
}

/** The share of a chapter that has played: 0 before it, 1 after it. */
export function progressIn(scenario: SimulationScenario, id: ChapterId, t: number): number {
  const chapter = chapterOf(scenario, id);
  if (!chapter) return t >= startOf(scenario, id) ? 1 : 0;
  return Math.max(0, Math.min(1, (t - chapter.start) / chapter.duration));
}

/** The hour of the market model at a time. Null outside the market chapter. */
export function marketHourAt(scenario: SimulationScenario, t: number): number | null {
  const chapter = chapterOf(scenario, "market");
  if (!chapter || !scenario.market) return null;
  if (t < chapter.start || t >= chapter.start + chapter.duration) return null;
  const share = (t - chapter.start) / chapter.duration;
  return Math.min(scenario.market.hours - 1, Math.floor(share * scenario.market.hours));
}

// ─── The sentences ──────────────────────────────────────────────────────────────────────────────

/** What happens in a chapter, in one or two sentences, from the engine numbers. */
export function captionOf(scenario: SimulationScenario, id: ChapterId): string {
  const { asset, counts, result, market } = scenario;
  const flow = result.load_flow;
  if (id === "before") {
    const state =
      asset.kind === "site"
        ? `${asset.name} is not connected.`
        : asset.kind === "country"
          ? `All generation in ${asset.name} is in service.`
          : asset.kind === "area"
            ? "The grid is in its base case."
            : `${asset.name} is in service.`;
    return flow
      ? `${state} The lines show the power flow of the base case.`
      : `${state} This scenario type has no load flow, so the map shows no line flows.`;
  }
  if (id === "event") {
    return `${asset.name}: ${asset.what.charAt(0).toLowerCase()}${asset.what.slice(1)}.`;
  }
  if (id === "frequency" && flow?.frequency) {
    const f = flow.frequency;
    return (
      `${formatMw(f.loss_mw)} is lost at once. The frequency falls to ${f.nadir_hz.toFixed(3)} Hz after ${Math.round(f.nadir_at_s)} s. ` +
      (f.load_shedding
        ? "It reaches 49.0 Hz: automatic load shedding starts."
        : "It stays above 49.0 Hz: no automatic load shedding.")
    );
  }
  if (id === "flows") {
    const parts: string[] = [];
    const moved = scenario.story.filter((line) => line.state === "none").length;
    parts.push(
      moved > 0
        ? `The power takes other paths: ${moved} ${plural(moved, "line")} with a material change.`
        : "No line has a material change of its flow.",
    );
    parts.push(
      counts.newOverloads > 0
        ? `${counts.newOverloads} ${plural(counts.newOverloads, "line")} ${counts.newOverloads === 1 ? "goes" : "go"} over ${counts.newOverloads === 1 ? "its" : "their"} rating.`
        : "No line goes over its rating.",
    );
    if (counts.newWatch > 0) {
      parts.push(
        `${counts.newWatch} ${plural(counts.newWatch, "line")} ${counts.newWatch === 1 ? "comes" : "come"} above 70 % of ${counts.newWatch === 1 ? "its" : "their"} rating.`,
      );
    }
    if (counts.unservedMw > 0) parts.push(`${formatMw(counts.unservedMw)} of load is cut off.`);
    return parts.join(" ");
  }
  if (id === "market" && market) {
    return market.headline;
  }
  if (id === "result") return result.headline;
  return "";
}

/** The zone whose mean price changes the most in the scenario. */
export function mostAffectedZone(market: MarketModel): MarketModel["changes"][number] | undefined {
  return market.changes.reduce<MarketModel["changes"][number] | undefined>(
    (top, change) =>
      !top || Math.abs(change.priceChange) > Math.abs(top.priceChange) ? change : top,
    undefined,
  );
}

/** The sentence of one hour of the market model, for the zone whose price changes the most. */
export function marketCaption(market: MarketModel, hour: number): string {
  const top = mostAffectedZone(market)?.zone;
  const shown = market.zones.find((zone) => zone.zone === top) ?? market.zones[0];
  if (!shown) return market.headline;
  const mw = shown.riskImport[hour] ?? 0;
  const parts = [
    `${countryName(shown.zone)} ${mw >= 0 ? "imports" : "exports"} ${formatMw(Math.abs(mw))}.`,
  ];
  const price = shown.riskPrice?.[hour];
  const base = shown.basePrice?.[hour];
  if (price !== undefined && base !== undefined) {
    const change = price - base;
    parts.push(
      `Price ${formatEur(price)}/MWh` +
        (Math.abs(change) >= 0.05
          ? `, ${change > 0 ? "+" : "−"}${formatEur(Math.abs(change))} against the baseline.`
          : ", the same as the baseline."),
    );
  }
  return parts.join(" ");
}
