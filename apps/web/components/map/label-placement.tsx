"use client";

// The labels of the map simulation are HTML (scenario-layers.tsx), so MapLibre does not place them: two
// labels, or a label and a place name of the basemap, could cover each other. This file places them.
// - Each label has its places in order: below, above, right or left of its point, or on it. In the order
//   of priority, a label takes the first place that no label before it covers, and that is in the open
//   part of the map (not under the panel, the timeline or the bar at the top). A place that also keeps
//   the marks free (plants, substations, the asset) comes first. While the map moves, a label keeps its
//   place as long as that place stays free, so that the labels do not jump. When the map stops, each
//   label takes the first free place of its order again, with a short glide. A label with no free place
//   hides, as a place name of the basemap does, and comes back when a place is free again.
// - Each label that shows has an empty box of its size in a symbol layer above the place names of the
//   basemap. MapLibre places that layer before the names, so a name moves away from a label, or hides.
import type { GeoJSONSource, Map as MapInstance } from "maplibre-gl";
import { type ReactNode, useEffect } from "react";
import { Layer, Source, useMap } from "react-map-gl/maplibre";
import { lengthPx } from "./css-length";
import { SLOT } from "./layer-order";

export type LabelPlace = "below" | "above" | "right" | "left" | "center";

type Box = { left: number; top: number; right: number; bottom: number };
type BoxFeature = {
  type: "Feature";
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: { image: string; anchor: string; offset: [number, number] };
};
type BoxCollection = { type: "FeatureCollection"; features: BoxFeature[] };

const LABEL_ATTR = "data-map-label";
const BOX_SOURCE = "sim-label-boxes";
const BOX_LAYER = "sim-label-boxes";
const EMPTY: BoxCollection = { type: "FeatureCollection", features: [] };
/** Free space between two labels, in px. */
const LABEL_GAP = 3;
/** Half the side of the box of a mark (a plant square, a substation dot), in px. */
const MARK_HALF = 8;
/** The bar with the scenario picker covers the top of the map. */
const BAR_PX = 68;
/** The empty boxes for the basemap names come in sizes of this step, so that the map has few images. */
const SIZE_STEP = 8;

/** The translate of a label at a place. In % of its size: the label stays centred when its text changes. */
function translateOf(place: LabelPlace, gap: number): string {
  if (place === "below") return `translate(-50%, ${gap}px)`;
  if (place === "above") return `translate(-50%, calc(-100% - ${gap}px))`;
  if (place === "right") return `translate(${gap}px, -50%)`;
  if (place === "left") return `translate(calc(-100% - ${gap}px), -50%)`;
  return "translate(-50%, -50%)";
}

/** The box of a label of `w` × `h` px at a place next to the point `x`, `y` of the map. */
function boxOf(place: LabelPlace, gap: number, x: number, y: number, w: number, h: number): Box {
  const left = place === "right" ? x + gap : place === "left" ? x - gap - w : x - w / 2;
  const top = place === "below" ? y + gap : place === "above" ? y - gap - h : y - h / 2;
  return { left, top, right: left + w, bottom: top + h };
}

/** The anchor and the offset of the empty box of a place, for the symbol layer. */
const ICON_ANCHOR: Record<LabelPlace, string> = {
  below: "top",
  above: "bottom",
  right: "left",
  left: "right",
  center: "center",
};
function iconOffset(place: LabelPlace, gap: number): [number, number] {
  if (place === "below") return [0, gap];
  if (place === "above") return [0, -gap];
  if (place === "right") return [gap, 0];
  if (place === "left") return [-gap, 0];
  return [0, 0];
}

const overlaps = (a: Box, b: Box, pad = 0) =>
  a.left < b.right + pad &&
  b.left < a.right + pad &&
  a.top < b.bottom + pad &&
  b.top < a.bottom + pad;
const inside = (a: Box, b: Box) =>
  a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom;

/**
 * A label of the simulation. Put it in a `<Marker>` with the anchor "center": it is a point of no size,
 * and its box takes one of `places`, `gap` px from the point. A lower `priority` is placed first.
 */
export function PlacedLabel({
  point,
  places,
  gap,
  priority,
  children,
}: {
  point: [number, number];
  places: LabelPlace[];
  gap: number;
  priority: number;
  children: ReactNode;
}) {
  return (
    <div
      {...{ [LABEL_ATTR]: "" }}
      data-priority={priority}
      data-places={places.join(" ")}
      data-gap={gap}
      data-lng={point[0]}
      data-lat={point[1]}
      className="pointer-events-none relative size-0 transition-opacity duration-200 ease-out"
    >
      <div
        className="absolute top-0 left-0 w-max data-placed:duration-200 data-placed:ease-out-strong motion-safe:data-placed:transition-transform"
        style={{ transform: translateOf(places[0] ?? "center", gap) }}
      >
        {children}
      </div>
    </div>
  );
}

/** The open part of the map: not under the bar at the top, the panel or the timeline. */
function openArea(container: HTMLElement): Box {
  const panel = lengthPx(container, "var(--sim-panel-w)");
  return {
    left: 0,
    top: BAR_PX,
    right: container.clientWidth - (panel > 0 ? panel + 12 : 0),
    bottom: container.clientHeight - lengthPx(container, "var(--sim-timeline-h)") - 8,
  };
}

/** The empty box image of a size, added once. */
function boxImage(map: MapInstance, w: number, h: number): string {
  const width = Math.ceil(w / SIZE_STEP) * SIZE_STEP;
  const height = Math.ceil(h / SIZE_STEP) * SIZE_STEP;
  const id = `sim-label-box-${width}x${height}`;
  if (!map.hasImage(id))
    map.addImage(id, { width, height, data: new Uint8Array(width * height * 4) });
  return id;
}

/**
 * Places the labels of the simulation (`PlacedLabel`) when the map moves, when a label comes or goes and
 * when the size of a label changes. `marks` are the points of the marks that a label should keep free.
 */
export function LabelPlacement({ marks }: { marks: [number, number][] }) {
  const { current } = useMap();

  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    const root = map.getCanvasContainer();
    const container = map.getContainer();
    let open = openArea(container);
    let boxesKey = "";
    const observed = new WeakSet<Element>();
    // The text of a label changes with the playhead, so its size changes: place again.
    const sizes = new ResizeObserver(() => place());

    /** `settle`: the map stopped, so each label takes the first free place of its order again. */
    const place = (settle = false) => {
      const labels = Array.from(root.querySelectorAll<HTMLElement>(`[${LABEL_ATTR}]`)).sort(
        (a, b) => Number(a.dataset.priority) - Number(b.dataset.priority),
      );
      const markBoxes = marks.map((point) => {
        const { x, y } = map.project(point);
        return {
          left: x - MARK_HALF,
          top: y - MARK_HALF,
          right: x + MARK_HALF,
          bottom: y + MARK_HALF,
        };
      });
      const taken: Box[] = [];
      const features: BoxFeature[] = [];

      for (const label of labels) {
        const box = label.firstElementChild;
        if (!(box instanceof HTMLElement)) continue;
        if (!observed.has(box)) {
          observed.add(box);
          sizes.observe(box);
        }
        const w = box.offsetWidth;
        const h = box.offsetHeight;
        // A label that this screen does not show (a plant label on a phone).
        if (w === 0 || h === 0) continue;
        const lng = Number(label.dataset.lng);
        const lat = Number(label.dataset.lat);
        const gap = Number(label.dataset.gap);
        const { x, y } = map.project([lng, lat]);
        const places = (label.dataset.places ?? "center").split(" ") as LabelPlace[];

        // 0: free, in the open part and off the marks; 1: on a mark; 2: not in the open part.
        const options = places.flatMap((option) => {
          const rect = boxOf(option, gap, x, y, w, h);
          if (taken.some((other) => overlaps(other, rect, LABEL_GAP))) return [];
          const tier = !inside(rect, open) ? 2 : markBoxes.some((m) => overlaps(m, rect)) ? 1 : 0;
          return [{ place: option, rect, tier }];
        });
        const best = Math.min(...options.map((option) => option.tier));
        const chosen =
          options.find(
            (option) => !settle && option.tier === best && option.place === label.dataset.place,
          ) ?? options.find((option) => option.tier === best);

        if (!chosen) {
          if (label.style.opacity !== "0") label.style.opacity = "0";
          continue;
        }
        if (label.style.opacity === "0") label.style.opacity = "";
        if (label.dataset.place !== chosen.place) {
          const first = label.dataset.place === undefined;
          label.dataset.place = chosen.place;
          box.style.transform = translateOf(chosen.place, gap);
          // A new label takes its first place at once; a later change of place glides.
          if (first) requestAnimationFrame(() => box.setAttribute("data-placed", ""));
        }
        taken.push(chosen.rect);
        features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: [lng, lat] },
          properties: {
            image: boxImage(map, w, h),
            anchor: ICON_ANCHOR[chosen.place],
            offset: iconOffset(chosen.place, gap),
          },
        });
      }

      const key = JSON.stringify(features.map((f) => [f.geometry, f.properties]));
      if (key === boxesKey) return;
      const source = map.getSource<GeoJSONSource>(BOX_SOURCE);
      if (!source) return;
      source.setData({ type: "FeatureCollection", features });
      boxesKey = key;
    };

    // A label comes or goes, or its content changes.
    const children = new MutationObserver(() => place());
    children.observe(root, { childList: true, subtree: true });
    const onResize = () => {
      open = openArea(container);
      place();
    };
    const onMove = () => place();
    const onMoveEnd = () => place(true);
    map.on("move", onMove);
    map.on("moveend", onMoveEnd);
    map.on("resize", onResize);
    place();
    return () => {
      sizes.disconnect();
      children.disconnect();
      map.off("move", onMove);
      map.off("moveend", onMoveEnd);
      map.off("resize", onResize);
    };
  }, [current, marks]);

  return (
    <Source id={BOX_SOURCE} type="geojson" data={EMPTY}>
      <Layer
        id={BOX_LAYER}
        type="symbol"
        // Above the place names of the basemap, so MapLibre places the boxes first.
        beforeId={SLOT.nodeBase}
        layout={{
          "icon-image": ["get", "image"],
          "icon-anchor": ["get", "anchor"],
          "icon-offset": ["get", "offset"],
          "icon-allow-overlap": true,
          "icon-ignore-placement": false,
          "icon-padding": 0,
        }}
      />
    </Source>
  );
}
