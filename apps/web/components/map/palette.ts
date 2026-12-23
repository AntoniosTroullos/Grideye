// The style of the live map (map-style-v3, user requests of 2026-12-10): the colours, the line widths and
// the mark sizes that all map layers share. The rules:
// - Hue has one meaning each. Blue is the grid of Elia Group (Elia in Belgium, 50Hertz in Germany). Grey
//   is every other operator. Ink is a plant or an outage. Red and orange are only the action levels
//   (Act now, Prepare) of an event, a forecast or a scenario.
// - Voltage is the width of a line, not its colour. A dashed line is HVDC, or a line that is planned.
// - Every colour is solid: no opacity on a line, so two lines that cross do not make a darker spot.
// - No icons on the map. A shape says what a mark is: a line, a hollow dot (substation), a square
//   (plant), a ring around a square (outage: dark is forced, grey is planned), a dot (event), a diamond
//   (weather forecast).
// - The basemap is quiet: its roads show only close up, its place names are grey and not black, and
//   its city dots are removed (layer-order.tsx). So a grey line is a grid line, and a dot is a mark.
// - A mark is the strongest thing on the map (v3). The basemap is light (land #f2f3f0, water #c2c8ca),
//   so a mark is dark or has a dark edge of its own hue: 6:1 or more on the land and 4:1 or more on the
//   water (the values are in globals.css). A white halo keeps it clear of the lines below it. A line
//   has 3:1 or more on the land.
//
// MapLibre needs colour values, not CSS variables, so `mapPalette` reads the tokens of globals.css one
// time in the browser. The map follows the theme, and no layer has a colour of its own.

export interface MapPalette {
  /** Elia Group lines and their nodes. */
  grid: string;
  /** The 150 kV and 70 kV lines of Belgium, and the grid behind a scenario result. */
  gridMinor: string;
  /** The lines of the other operators, and planned lines. */
  partner: string;
  /** The marks of the other operators (substation, plant), and the ring of a planned outage. */
  partnerMark: string;
  /** A plant in the Elia Group area. */
  plant: string;
  /** The dark edge of an "Act now" mark and of a "Prepare" mark. */
  actEdge: string;
  prepareEdge: string;
  /** The city names of the basemap. */
  label: string;
  /** The fill of a node, and the casing under a line. */
  card: string;
  ink: string;
  muted: string;
  critical: string;
  warning: string;
  balanced: string;
  /** Model output that is not a part of the grid: the links of the zonal market model. */
  model: string;
}

/** The values of globals.css on 2026-12-10, for a token that the browser cannot give. */
const FALLBACK: MapPalette = {
  grid: "#0051c3",
  gridMinor: "#4f86d6",
  partner: "#7a879b",
  partnerMark: "#4b566b",
  plant: "#1d1f24",
  actEdge: "#7a1610",
  prepareEdge: "#7a3a05",
  label: "#3f4654",
  card: "#ffffff",
  ink: "#1d1f24",
  muted: "#667085",
  critical: "#d92d20",
  warning: "#d9680b",
  balanced: "#0e8a44",
  model: "#6941c6",
};

const TOKENS: Record<keyof MapPalette, string> = {
  grid: "--map-grid",
  gridMinor: "--map-grid-minor",
  partner: "--map-partner",
  partnerMark: "--map-partner-mark",
  plant: "--map-plant",
  actEdge: "--map-act-edge",
  prepareEdge: "--map-prepare-edge",
  label: "--foreground-soft",
  card: "--card",
  ink: "--foreground",
  muted: "--muted-foreground",
  critical: "--critical",
  warning: "--warning",
  balanced: "--balanced",
  model: "--model",
};

let cached: MapPalette | null = null;

/** The colours of the map, from the tokens of globals.css. */
export function mapPalette(): MapPalette {
  if (cached) return cached;
  if (typeof document === "undefined") return FALLBACK;
  const css = getComputedStyle(document.documentElement);
  const palette = { ...FALLBACK };
  for (const key of Object.keys(TOKENS) as (keyof MapPalette)[]) {
    const value = css.getPropertyValue(TOKENS[key]).trim();
    // MapLibre reads hex, rgb and hsl colours. Another form keeps the fallback.
    if (/^(#|rgb|hsl)/i.test(value)) palette[key] = value;
  }
  cached = palette;
  return palette;
}

type ZoomWidth = ["interpolate", ["linear"], ["zoom"], ...number[]];

/** Line widths in px by zoom. The voltage of a line is its width. */
export const LINE_WIDTH = {
  grid380: ["interpolate", ["linear"], ["zoom"], 5, 1.8, 8, 2.8, 11, 4.2],
  grid220: ["interpolate", ["linear"], ["zoom"], 5, 1, 8, 1.7, 11, 2.8],
  /** White under a 380 kV line: 1 px more on each side, so it stays clear of the basemap. */
  casing: ["interpolate", ["linear"], ["zoom"], 5, 3.4, 8, 4.8, 11, 6.2],
  minor150: ["interpolate", ["linear"], ["zoom"], 7, 0.9, 10, 1.7, 13, 2.4],
  minor70: ["interpolate", ["linear"], ["zoom"], 8.5, 0.7, 11, 1.1, 13, 1.7],
  partner380: ["interpolate", ["linear"], ["zoom"], 4, 0.9, 8, 1.4, 11, 2.2],
  partner220: ["interpolate", ["linear"], ["zoom"], 6, 0.6, 9, 1, 12, 1.5],
} satisfies Record<string, ZoomWidth>;

/** The dash of an HVDC link, and the dash of a planned line (in line widths). */
export const DASH = { hvdc: [3, 2], planned: [1.5, 2] };

/** Radius in px of a node (substation) by zoom, without its stroke. */
export const NODE_RADIUS = {
  grid: ["interpolate", ["linear"], ["zoom"], 6.5, 2.4, 9, 3.8, 12, 5.4],
  partner: ["interpolate", ["linear"], ["zoom"], 7.5, 1.9, 10, 2.9, 12, 4],
  minor: ["interpolate", ["linear"], ["zoom"], 9.5, 2, 13, 3.8],
} satisfies Record<string, ZoomWidth>;

/** Width in px of the ring of a node. The fill is white. */
export const NODE_STROKE = { grid: 2, partner: 1.6, minor: 1.3 };

/** The white halo around a mark, and the dark edge of an event dot and a forecast diamond, in px. */
export const MARK = { halo: 2, edge: 1.5 };

/** A mark is smaller when the map is far out, so the marks of Europe do not cover each other. */
export const MARK_SCALE = { farZoom: 4, farScale: 0.75, fullZoom: 7 };
/** The scale of a mark image by zoom (`icon-size`). */
export const MARK_ICON_SIZE = [
  "interpolate",
  ["linear"],
  ["zoom"],
  MARK_SCALE.farZoom,
  MARK_SCALE.farScale,
  MARK_SCALE.fullZoom,
  1,
] satisfies ZoomWidth;
