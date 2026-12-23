"use client";

// The outages on the live map, from ENTSO-E (DE, FR, NL) and from Elia
// Open Data (Belgium): a ring around each plant with units out, a dashed line between the two stations
// of a line that is out, and a ring around the station of a transformer that is out. Dark and thick: at
// least one forced (not planned) outage. Grey and thin: planned only. The ring grows with the
// unavailable MW, and the ring of a plant under 300 MW shows only from zoom 7. An outage has no red or
// orange: those are the action levels of the events and the forecast (palette.ts).
// The sources give no coordinates: the place comes from the names (outage-match-v2), so an outage with
// no match is not on the map, and the legend says how many. The stored rows are snapshots
// (data_origin reference), not live data: the legend and the panel say so.
import type { OutageMapItem, OutageMapResponse } from "@grideye/shared";
import type { ExpressionSpecification } from "maplibre-gl";
import { useMemo } from "react";
import { Layer, Source } from "react-map-gl/maplibre";
import { formatCount, formatUtc, formatUtcDate } from "@/lib/format";
import type { InspectedAsset } from "./belgium-grid-layers";
import { SLOT } from "./layer-order";
import { MARK_PLACEMENT, PLANT_MAX_DIAGONAL, PLANT_SMALL_IMAGE } from "./map-symbols";
import {
  LINE_WIDTH,
  MARK,
  MARK_ICON_SIZE,
  MARK_SCALE,
  mapPalette,
  NODE_RADIUS,
  NODE_STROKE,
} from "./palette";

/** The ids of the layers that answer a click (map-view.tsx). */
export const OUTAGE_LAYER_IDS = { rings: "outage-rings", lines: "outage-lines" } as const;

/** The smallest ring is clear of the corners of the largest plant square. */
const RING_MIN = Math.ceil(PLANT_MAX_DIAGONAL / 2) + 1;
/** Radius of the ring in px by the unavailable MW, at full scale. `inset` makes it smaller. */
const ringByMw = (inset: number): ExpressionSpecification => [
  "interpolate",
  ["linear"],
  ["get", "mw"],
  0,
  RING_MIN - inset,
  500,
  RING_MIN + 1.5 - inset,
  1500,
  RING_MIN + 4 - inset,
  4000,
  RING_MIN + 7.5 - inset,
];
/** The radius of the ring by zoom: it follows the scale of the plant square inside it (MARK_SCALE). */
const ringRadius = (inset = 0): ExpressionSpecification => [
  "interpolate",
  ["linear"],
  ["zoom"],
  MARK_SCALE.farZoom,
  ["*", MARK_SCALE.farScale, ringByMw(inset)],
  MARK_SCALE.fullZoom,
  ringByMw(inset),
];
/** Width in px of the ring: thick for a forced outage, thin for a planned one. `extra`: the halo. */
const ringWidth = (extra = 0): ExpressionSpecification => [
  "interpolate",
  ["linear"],
  ["zoom"],
  MARK_SCALE.farZoom,
  ["case", ["get", "forced"], 2.2 + extra, 1.5 + extra],
  MARK_SCALE.fullZoom,
  ["case", ["get", "forced"], 3 + extra, 2 + extra],
];

export function OutageLayers({ items, visible }: { items: OutageMapItem[]; visible: boolean }) {
  const color = useMemo(() => mapPalette(), []);
  const data = useMemo(
    () => ({
      type: "FeatureCollection" as const,
      features: items.map((item) => ({
        type: "Feature" as const,
        geometry: item.geometry,
        properties: {
          id: item.id,
          forced: item.forced,
          mw: item.unavailableMw ?? 0,
          plant: item.asset === "plant",
        },
      })),
    }),
    [items],
  );

  const outageColor: ExpressionSpecification = [
    "case",
    ["get", "forced"],
    color.ink,
    color.partnerMark,
  ];
  const isLine: ExpressionSpecification = ["==", ["geometry-type"], "LineString"];
  // A filter reads the zoom as a whole number. A transformer has no MW: its ring shows at each zoom.
  const isRing: ExpressionSpecification = [
    "all",
    ["==", ["geometry-type"], "Point"],
    ["any", ["!", ["get", "plant"]], [">=", ["get", "mw"], 300], [">=", ["zoom"], 7]],
  ];
  const isPlantRing: ExpressionSpecification = ["all", isRing, ["get", "plant"]];
  const isStationRing: ExpressionSpecification = ["all", isRing, ["!", ["get", "plant"]]];
  const visibility = visible ? "visible" : "none";

  return (
    <Source id="outage-src" type="geojson" data={data}>
      {/* A line that is out: white over the grid line, then the dashes. The line under it looks cut. */}
      <Layer
        id="outage-lines-casing"
        type="line"
        beforeId={SLOT.lineMarks}
        filter={isLine}
        layout={{ visibility, "line-cap": "butt" }}
        paint={{ "line-color": color.card, "line-width": LINE_WIDTH.casing }}
      />
      <Layer
        id={OUTAGE_LAYER_IDS.lines}
        type="line"
        beforeId={SLOT.lineMarks}
        filter={isLine}
        layout={{ visibility, "line-cap": "butt" }}
        paint={{
          "line-color": outageColor,
          "line-width": LINE_WIDTH.grid380,
          "line-dasharray": [1.2, 1.2],
        }}
      />
      {/* A plant with units out: a ring around its square, on a white ring so it stays clear. The
          plant layer hides a small plant when the map is far out. So each ring has a small square of
          its own, below the plant layers: a ring is never empty. */}
      <Layer
        id="outage-plants"
        type="symbol"
        beforeId={SLOT.nodeBase}
        filter={isPlantRing}
        layout={{
          visibility,
          "icon-image": PLANT_SMALL_IMAGE,
          "icon-size": MARK_ICON_SIZE,
          ...MARK_PLACEMENT,
        }}
      />
      {/* A transformer that is out: the ring is around its station. The hollow dot of the station is
          also here, below the substation layer, for the zooms and the switch that hide that layer. */}
      <Layer
        id="outage-stations"
        type="circle"
        beforeId={SLOT.nodeBase}
        filter={isStationRing}
        layout={{ visibility }}
        paint={{
          "circle-radius": NODE_RADIUS.grid,
          "circle-color": color.card,
          "circle-stroke-color": outageColor,
          "circle-stroke-width": NODE_STROKE.grid,
        }}
      />
      <Layer
        id="outage-rings-casing"
        type="circle"
        beforeId={SLOT.marks}
        filter={isRing}
        layout={{ visibility }}
        paint={{
          // The stroke of a circle is outside its radius: 1 px less gives 1 px of white on each side.
          "circle-radius": ringRadius(MARK.halo / 2),
          "circle-opacity": 0,
          "circle-stroke-color": color.card,
          "circle-stroke-width": ringWidth(MARK.halo),
        }}
      />
      <Layer
        id={OUTAGE_LAYER_IDS.rings}
        type="circle"
        beforeId={SLOT.marks}
        filter={isRing}
        layout={{ visibility }}
        paint={{
          "circle-radius": ringRadius(),
          "circle-opacity": 0,
          "circle-stroke-color": outageColor,
          "circle-stroke-width": ringWidth(),
        }}
      />
    </Source>
  );
}

/**
 * The text of the data sources: a snapshot says its date and that it is not live data. `ids`: only
 * these sources (the sources of one item); without it, all sources of the stored outages.
 */
export function outageSourceText(
  data: Pick<OutageMapResponse, "sources">,
  ids?: readonly string[],
): string {
  return data.sources
    .filter((source) => !ids || ids.includes(source.id))
    .map((source) => {
      if (source.dataOrigin === "live") return source.name;
      return source.asOf
        ? `${source.name} · snapshot of ${formatUtcDate(source.asOf)}, not live`
        : `${source.name} · snapshot, not live`;
    })
    .join(". ");
}

/** The word for one unit of an item, and for many. */
const UNIT_LABEL: Record<OutageMapItem["asset"], [string, string]> = {
  plant: ["Unit", "Units"],
  line: ["Circuit", "Circuits"],
  transformer: ["Transformer", "Transformers"],
  station: ["Grid element", "Grid elements"],
};

/** The panel of one plant, line or station with an outage. */
export function inspectOutage(
  item: OutageMapItem,
  data: Pick<OutageMapResponse, "sources">,
): InspectedAsset {
  const names = item.units.map((unit) => unit.name);
  const lastEnd = item.units.reduce(
    (latest, unit) => (unit.endAt > latest ? unit.endAt : latest),
    item.units[0]?.endAt ?? "",
  );
  const [one, many] = UNIT_LABEL[item.asset];
  // A grid element has no MW in the data of Elia. Its panel gives the reason in place of "MW not given".
  const reasons = [...new Set(item.units.flatMap((unit) => (unit.reason ? [unit.reason] : [])))];
  const gridElement = item.asset !== "plant";
  return {
    kind: `${item.forced ? "Forced" : "Planned"} outage · ${item.asset}`,
    name: item.name,
    facts: [
      ...(item.unavailableMw !== null || !gridElement
        ? [
            {
              label: "Unavailable",
              value:
                item.unavailableMw === null
                  ? "MW not given"
                  : `Up to ${formatCount(Math.round(item.unavailableMw))} MW`,
            },
          ]
        : []),
      {
        label: names.length === 1 ? one : many,
        value:
          names.length <= 3
            ? names.join(", ")
            : `${names.slice(0, 3).join(", ")} and ${names.length - 3} more`,
      },
      ...(gridElement && reasons.length === 1
        ? [{ label: "Reason", value: reasons[0] ?? "" }]
        : []),
      { label: "Until", value: lastEnd ? formatUtc(lastEnd) : "Open end" },
    ],
    source: outageSourceText(data, item.sources),
  };
}
