"use client";

// The marks of the map that are not lines or circles (map-style-v3, palette.ts). A shape says what a
// mark is, with no icon:
// - a square is a plant. Its size is the capacity class. Its tone is the place: ink in the Elia Group
//   area, dark grey for the other operators, hollow for a plant that is not in operation;
// - a diamond is an item of the weather forecast: red for Act, orange for Prepare;
// - a dot is an event: red for Act now, orange for Prepare. A ring around the dot says that the place
//   is only a region or a country.
// Each mark has a white halo, so it stays clear of a line or of another mark below it. A diamond and a
// dot also have a dark edge of their own hue, because red and orange alone are weak on the light
// basemap. These marks are images, so MapLibre knows their place: a place name of the basemap moves
// away from a mark, or hides, and a mark never covers a name (layer-order.tsx).
// MapLibre has no square or diamond mark, so they are small images drawn here. The map gets them when
// it is ready, and again when a layer asks for one that it does not have (`styleimagemissing`).
import type { ExpressionSpecification } from "maplibre-gl";
import { useEffect } from "react";
import { Layer, useMap } from "react-map-gl/maplibre";
import { SLOT } from "./layer-order";
import { MARK, MARK_ICON_SIZE, type MapPalette, mapPalette } from "./palette";

export type PlantTone = "group" | "partner" | "idle";
export type DiamondTone = "act" | "prepare";
export type EventTone = "act_now" | "prepare" | "other";

/** The capacity classes of a plant: the side of its square in px, and the zoom from which it shows. */
const PLANT_CLASSES = [
  { key: "l", side: 14, minMw: 1000, maxMw: null, minzoom: 0, label: "1,000 MW or more" },
  { key: "m", side: 11, minMw: 300, maxMw: 1000, minzoom: 6, label: "300 to 1,000 MW" },
  { key: "s", side: 8, minMw: null, maxMw: 300, minzoom: 7.5, label: "under 300 MW" },
] as const;

/** The largest square with its halo, from corner to corner, in px. An outage ring must be larger. */
export const PLANT_MAX_DIAGONAL = (PLANT_CLASSES[0].side + 2 * MARK.halo) * Math.SQRT2;

const PLANT_TONES: PlantTone[] = ["group", "partner", "idle"];
const DIAMOND_TONES: DiamondTone[] = ["act", "prepare"];
/** Width and height of the diamond in px, with its edge and its halo. */
export const DIAMOND_SIZE = 22;
/** Width in px of the ink edge of a hollow square. */
const IDLE_EDGE = 2;

const EVENT_TONES: EventTone[] = ["act_now", "prepare", "other"];
/** Radius in px of the fill of an event dot. */
const EVENT_RADIUS: Record<EventTone, number> = { act_now: 7, prepare: 6, other: 5 };
/** The ring of an event whose place is a region or a country: its radius and its width in px. */
const EVENT_RING = { radius: 14.5, width: 1.5 };

const plantImageId = (tone: string, key: string) => `plant-${tone}-${key}`;
/** The smallest square: the mark of a plant with an outage, when its own square is not on the map. */
export const PLANT_SMALL_IMAGE = plantImageId("partner", "s");
/** The square of a plant in a simulation: in operation, and out of service (hollow). One size. */
export const SIM_PLANT_IMAGE = { on: plantImageId("group", "m"), off: plantImageId("idle", "m") };
export const diamondImageId = (tone: DiamondTone) => `diamond-${tone}`;
/** The image of an event dot. `wide`: with the ring of a place that is a region or a country. */
export const eventImageId = (tone: EventTone, wide: boolean) =>
  `event-${tone}${wide ? "-wide" : ""}`;

function canvas(size: number): CanvasRenderingContext2D | null {
  const element = document.createElement("canvas");
  element.width = size;
  element.height = size;
  return element.getContext("2d");
}

function drawSquare(side: number, tone: PlantTone, palette: MapPalette, ratio: number) {
  // Whole device pixels, so the edges of the square are sharp.
  const halo = Math.round(MARK.halo * ratio);
  const size = side * ratio + 2 * halo;
  const ctx = canvas(size);
  if (!ctx) return null;
  const square = (inset: number, colour: string) => {
    ctx.fillStyle = colour;
    ctx.fillRect(inset, inset, size - 2 * inset, size - 2 * inset);
  };
  square(0, palette.card);
  square(halo, tone === "partner" ? palette.partnerMark : palette.plant);
  if (tone === "idle") square(halo + IDLE_EDGE * ratio, palette.card);
  return ctx.getImageData(0, 0, size, size);
}

function drawDiamond(tone: DiamondTone, palette: MapPalette, ratio: number) {
  const size = DIAMOND_SIZE * ratio;
  const ctx = canvas(size);
  if (!ctx) return null;
  const half = size / 2;
  // `inset` is along the axis of the diamond: a band of w px needs an inset of w × √2.
  const diamond = (band: number, colour: string) => {
    const inset = band * Math.SQRT2 * ratio;
    ctx.fillStyle = colour;
    ctx.beginPath();
    ctx.moveTo(half, inset);
    ctx.lineTo(size - inset, half);
    ctx.lineTo(half, size - inset);
    ctx.lineTo(inset, half);
    ctx.closePath();
    ctx.fill();
  };
  diamond(0, palette.card);
  diamond(MARK.halo, tone === "act" ? palette.actEdge : palette.prepareEdge);
  diamond(MARK.halo + MARK.edge, tone === "act" ? palette.critical : palette.warning);
  return ctx.getImageData(0, 0, size, size);
}

function drawEvent(tone: EventTone, wide: boolean, palette: MapPalette, ratio: number) {
  const radius = EVENT_RADIUS[tone];
  const outer = wide
    ? EVENT_RING.radius + EVENT_RING.width / 2 + 1
    : radius + MARK.edge + MARK.halo;
  const size = Math.ceil(outer * 2) * ratio;
  const ctx = canvas(size);
  if (!ctx) return null;
  const centre = size / 2;
  const arc = (r: number) => {
    ctx.beginPath();
    ctx.arc(centre, centre, r * ratio, 0, Math.PI * 2);
  };
  const disc = (r: number, colour: string) => {
    ctx.fillStyle = colour;
    arc(r);
    ctx.fill();
  };
  const ring = (width: number, colour: string) => {
    ctx.strokeStyle = colour;
    ctx.lineWidth = width * ratio;
    arc(EVENT_RING.radius);
    ctx.stroke();
  };
  const [fill, edge] =
    tone === "act_now"
      ? [palette.critical, palette.actEdge]
      : tone === "prepare"
        ? [palette.warning, palette.prepareEdge]
        : [palette.muted, palette.ink];
  if (wide) {
    ring(EVENT_RING.width + 2, palette.card);
    ring(EVENT_RING.width, edge);
  }
  disc(radius + MARK.edge + MARK.halo, palette.card);
  disc(radius + MARK.edge, edge);
  disc(radius, fill);
  return ctx.getImageData(0, 0, size, size);
}

/** Gives the map the images of the squares, the diamonds and the event dots. Put it inside the map. */
export function MapSymbols() {
  const { current } = useMap();

  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    const palette = mapPalette();
    const ratio = Math.min(3, Math.max(1, Math.round(window.devicePixelRatio || 1)));

    const images = new Map<string, () => ImageData | null>();
    for (const tone of PLANT_TONES) {
      for (const size of PLANT_CLASSES) {
        images.set(plantImageId(tone, size.key), () => drawSquare(size.side, tone, palette, ratio));
      }
    }
    for (const tone of DIAMOND_TONES) {
      images.set(diamondImageId(tone), () => drawDiamond(tone, palette, ratio));
    }
    for (const tone of EVENT_TONES) {
      for (const wide of [false, true]) {
        images.set(eventImageId(tone, wide), () => drawEvent(tone, wide, palette, ratio));
      }
    }

    const add = (id: string) => {
      const draw = images.get(id);
      if (!draw || map.hasImage(id)) return;
      const image = draw();
      if (image) map.addImage(id, image, { pixelRatio: ratio });
    };
    const onMissing = (event: { id: string }) => add(event.id);
    map.on("styleimagemissing", onMissing);
    for (const id of images.keys()) add(id);
    return () => {
      map.off("styleimagemissing", onMissing);
    };
  }, [current]);

  return null;
}

/**
 * The placement of a mark image. A mark always shows, also on another mark. It keeps its place in the
 * collision index of MapLibre, so a place name of the basemap does not go under it.
 */
export const MARK_PLACEMENT = {
  "icon-allow-overlap": true,
  "icon-ignore-placement": false,
} as const;

/** The ids of the plant layers of one source, for the clicks (map-view.tsx). */
export function plantLayerIds(prefix: string): string[] {
  return PLANT_CLASSES.map((size) => `${prefix}-${size.key}`);
}

/**
 * The square layers of a plant source: one for each capacity class, so that the small plants show only
 * close up. Put the result inside the `<Source>`. `mw` is the capacity property of a feature. `tone` is
 * one tone, or an expression that gives the tone of a feature.
 */
export function plantLayers({
  prefix,
  tone,
  visible,
  filter,
}: {
  prefix: string;
  tone: PlantTone | ExpressionSpecification;
  visible: boolean;
  filter?: ExpressionSpecification;
}) {
  const mw: ExpressionSpecification = ["get", "mw"];
  return PLANT_CLASSES.map((size) => {
    const inClass: ExpressionSpecification[] = [];
    if (size.minMw !== null) inClass.push([">=", mw, size.minMw]);
    if (size.maxMw !== null) inClass.push(["<", mw, size.maxMw]);
    const image: ExpressionSpecification | string =
      typeof tone === "string"
        ? plantImageId(tone, size.key)
        : ["concat", "plant-", tone, `-${size.key}`];
    return (
      <Layer
        key={size.key}
        id={`${prefix}-${size.key}`}
        type="symbol"
        beforeId={SLOT.nodes}
        minzoom={size.minzoom}
        filter={["all", ...inClass, ...(filter ? [filter] : [])]}
        layout={{
          visibility: visible ? "visible" : "none",
          "icon-image": image,
          "icon-size": MARK_ICON_SIZE,
          ...MARK_PLACEMENT,
        }}
      />
    );
  });
}
