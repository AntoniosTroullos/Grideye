"use client";

// The order of the map layers (map-style-v3, palette.ts). MapLibre puts a new layer above the layers
// that it already has, and some of our data arrives late (the Belgian grid, the events). Without a fixed
// order a late line would cover an event. So the map gets empty "slot" layers first, in a fixed order,
// and each data layer goes below its slot (`beforeId`). From the bottom:
//   partner  the grid of the other operators
//   minor    the 150 kV and 70 kV lines of Belgium
//   grid     the Elia Group lines, and the lines of a scenario result
//   lineMarks  a line that is out (outage layer), above the line itself
//   (the place names of the basemap)
//   nodeBase the small square of a plant with an outage, below the plant squares
//   nodes    substations and plants
//   marks    outages, events, the weather forecast
// The four line slots are below the place names of the basemap, so a name stays readable on a line.
// This file also makes the basemap quiet (`quietBasemap`).
import type { Map as MapInstance } from "maplibre-gl";
import { type ReactNode, useEffect, useState } from "react";
import { Layer, useMap } from "react-map-gl/maplibre";
import { mapPalette } from "./palette";

/** The roads of the basemap show from this zoom. Farther out they look like grid lines. */
const ROADS_FROM_ZOOM = 9;

/** The place names of the basemap that stay dark: a person finds a place by its city. */
const CITY_LABELS = new Set(["label_city_capital", "label_city", "label_town", "label_village"]);

/**
 * The places that a name can take, in order (`text-variable-anchor-offset`: an anchor, then its offset
 * in em). A city name is above its point, as in the basemap, then below, right or left of a mark. The
 * name of a country or a region is on its point, then above or below a mark.
 */
const LABEL_PLACES = {
  city: ["bottom", [0, -0.2], "top", [0, 1.15], "left", [1.15, 0], "right", [-1.15, 0]],
  area: ["center", [0, 0], "bottom", [0, -1.3], "top", [0, 1.3]],
} satisfies Record<string, (string | [number, number])[]>;

/**
 * Makes the basemap quiet, so that our marks are the strongest things on the map. The land, the water
 * and the borders stay as they are.
 * - Roads: hidden below ROADS_FROM_ZOOM.
 * - Place names: the basemap has them in black. A city name becomes soft ink, and the name of a
 *   country or a region becomes grey.
 * - City dots: removed. A small black dot next to a name looks like one of our marks.
 * - A name moves away from a mark. The marks that are images (plant, event, forecast item) are above
 *   the names, so MapLibre places them first. A name then takes the first of its places that is free
 *   (LABEL_PLACES), or it hides. Without this, a mark covers a part of the name.
 */
function quietBasemap(map: MapInstance) {
  const color = mapPalette();
  for (const layer of map.getStyle()?.layers ?? []) {
    const sourceLayer = "source-layer" in layer ? layer["source-layer"] : undefined;
    if (sourceLayer === "transportation") {
      const max = layer.maxzoom ?? 24;
      if (max <= ROADS_FROM_ZOOM) map.setLayoutProperty(layer.id, "visibility", "none");
      else if ((layer.minzoom ?? 0) < ROADS_FROM_ZOOM) {
        map.setLayerZoomRange(layer.id, ROADS_FROM_ZOOM, max);
      }
    } else if (sourceLayer === "place" && layer.type === "symbol") {
      map.setPaintProperty(
        layer.id,
        "text-color",
        CITY_LABELS.has(layer.id) ? color.label : color.muted,
      );
      if (layer.layout?.["icon-image"] !== undefined) {
        map.setLayoutProperty(layer.id, "icon-image", "");
      }
      map.setLayoutProperty(
        layer.id,
        "text-variable-anchor-offset",
        CITY_LABELS.has(layer.id) ? LABEL_PLACES.city : LABEL_PLACES.area,
      );
      map.setLayoutProperty(layer.id, "text-justify", "auto");
    }
  }
}

export const SLOT = {
  partner: "slot-partner",
  minor: "slot-minor",
  grid: "slot-grid",
  lineMarks: "slot-line-marks",
  nodeBase: "slot-node-base",
  nodes: "slot-nodes",
  marks: "slot-marks",
} as const;

const HIDDEN = { visibility: "none" } as const;

/** Adds the slots, then the layers in `children`. */
export function LayerSlots({ children }: { children: ReactNode }) {
  const { current } = useMap();
  // The first label layer of the basemap. Undefined: the style is not loaded. Null: it has no labels.
  const [labels, setLabels] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    const read = () => {
      const layers = map.getStyle()?.layers ?? [];
      if (layers.length === 0) return false;
      quietBasemap(map);
      setLabels(layers.find((layer) => layer.type === "symbol")?.id ?? null);
      return true;
    };
    if (read()) return;
    const onStyle = () => {
      if (read()) map.off("styledata", onStyle);
    };
    map.on("styledata", onStyle);
    return () => {
      map.off("styledata", onStyle);
    };
  }, [current]);

  if (labels === undefined) return null;
  const belowLabels = labels ?? undefined;
  return (
    <>
      <Layer id={SLOT.partner} type="background" beforeId={belowLabels} layout={HIDDEN} />
      <Layer id={SLOT.minor} type="background" beforeId={belowLabels} layout={HIDDEN} />
      <Layer id={SLOT.grid} type="background" beforeId={belowLabels} layout={HIDDEN} />
      <Layer id={SLOT.lineMarks} type="background" beforeId={belowLabels} layout={HIDDEN} />
      <Layer id={SLOT.nodeBase} type="background" layout={HIDDEN} />
      <Layer id={SLOT.nodes} type="background" layout={HIDDEN} />
      <Layer id={SLOT.marks} type="background" layout={HIDDEN} />
      {children}
    </>
  );
}
