"use client";

// The extreme-weather forecast on the map (wx-forecast-v1, docs/WEATHER_FORECAST.md): one diamond for
// each place and hazard that the rules heatmap part B puts on the map (Prepare, orange) or in a pop-up
// (Act or Emergency, red). Noise (Watch, or ensembles that disagree) is not drawn. The legend names the
// hazards. When the map has more than one hazard, each diamond also has its hazard as a label, where the
// map has room for it. The day and the probability are in the panel.
// The probability is the share of ensemble members over the threshold, a model output, not an
// observation.
import { useMemo } from "react";
import { Layer, Source } from "react-map-gl/maplibre";
import type { WeatherItem, WeatherKind } from "@/lib/queries/weather";
import type { InspectedAsset } from "./belgium-grid-layers";
import { SLOT } from "./layer-order";
import { diamondImageId, MARK_PLACEMENT } from "./map-symbols";
import { MARK_ICON_SIZE, mapPalette } from "./palette";

export const WEATHER_LABELS: Record<WeatherKind, string> = {
  storm: "Storm",
  icing: "Line icing",
  cold: "Cold",
  heat: "Heat",
  wildfire: "Wildfire",
  snow: "Snow",
  rain: "Heavy rain",
  river_flood: "River flood",
};

/** The id of the layer that answers a click (map-view.tsx). */
export const WEATHER_LAYER_ID = "wx-items";

/** The label font of the basemap (config.ts, OpenFreeMap "positron"). */
const LABEL_FONT = ["Noto Sans Regular"];

/** One item for each place and hazard: the highest level first, then the highest probability. */
export function shownWeather(items: WeatherItem[]): WeatherItem[] {
  const seen = new Set<string>();
  return items
    .filter((item) => item.show !== "noise")
    .sort((a, b) => (a.show === b.show ? b.pct - a.pct : a.show === "popup" ? -1 : 1))
    .filter((item) => {
      const key = `${item.kind}:${item.lat}:${item.lon}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

export function shortDay(day: string): string {
  return new Date(`${day}T12:00:00Z`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

/** The first message of the scenario chat for a forecast item (the box is filled, not sent). */
export function weatherPrompt(item: WeatherItem): string {
  return (
    `${WEATHER_LABELS[item.kind]} at ${item.place} (${item.country}) on ${shortDay(item.day)}: ` +
    `a chance of ${item.pct} % from the forecast rules. ` +
    `Place ${item.lat.toFixed(2)}° N, ${item.lon.toFixed(2)}° E. ` +
    `What if this hazard takes out a line or a substation near it?`
  );
}

export function inspectWeather(item: WeatherItem): InspectedAsset {
  const act = item.show === "popup";
  
  return {
    kind: `Weather forecast · ${item.sop.level ?? (act ? "Act" : "Prepare")}`,
    name: `${WEATHER_LABELS[item.kind]} at ${item.place}`,
    level: act ? "critical" : "warning",
    facts: [
      { label: "Day", value: `${shortDay(item.day)} · ${item.country}` },
      { label: "Chance", value: `${item.pct} %, from rules on the forecast` },
      ...(item.sop.rule ? [{ label: "Why", value: item.sop.rule }] : []),
      ...(item.sop.ruleId ? [{ label: "Rule", value: item.sop.ruleId }] : []),
    ],
    source: "Open-Meteo forecast · rule-based estimate, not an observation",
    actions: [
      {
        label: "Make scenarios",
        href: `/operations/scenarios/new?prompt=${encodeURIComponent(weatherPrompt(item))}`,
      },
    ],
  };
}

/** The hazards on the map now, in words, for the legend. */
export function weatherHazards(items: WeatherItem[]): string[] {
  return [...new Set(shownWeather(items).map((item) => WEATHER_LABELS[item.kind]))];
}

export function WeatherLayers({ items, visible }: { items: WeatherItem[]; visible: boolean }) {
  const color = useMemo(() => mapPalette(), []);
  const data = useMemo(() => {
    const shown = shownWeather(items);
    // With one hazard the legend says what each diamond is, so a label on each one is noise.
    const labels = new Set(shown.map((item) => item.kind)).size > 1;
    return {
      type: "FeatureCollection" as const,
      features: shown.map((item) => ({
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [item.lon, item.lat] },
        properties: {
          id: item.id,
          act: item.show === "popup",
          label: labels ? WEATHER_LABELS[item.kind] : "",
        },
      })),
    };
  }, [items]);

  return (
    <Source id="wx-src" type="geojson" data={data}>
      <Layer
        id={WEATHER_LAYER_ID}
        type="symbol"
        beforeId={SLOT.marks}
        layout={{
          visibility: visible ? "visible" : "none",
          "icon-image": ["case", ["get", "act"], diamondImageId("act"), diamondImageId("prepare")],
          "icon-size": MARK_ICON_SIZE,
          ...MARK_PLACEMENT,
          // Act before Prepare: its label gets the room first.
          "symbol-sort-key": ["case", ["get", "act"], 0, 1],
          "text-field": ["get", "label"],
          "text-font": LABEL_FONT,
          "text-size": 10.5,
          "text-anchor": "top",
          "text-offset": [0, 1.15],
          "text-optional": true,
        }}
        paint={{
          "text-color": color.plant,
          "text-halo-color": color.card,
          "text-halo-width": 1.4,
        }}
      />
    </Source>
  );
}
