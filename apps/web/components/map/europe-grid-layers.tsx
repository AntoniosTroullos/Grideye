"use client";

// The grid of Europe outside Belgium (grid-layers-v4) and the events on the map, in the style of
// palette.ts (map-style-v2). The grid is static GeoJSON in public/grid. Central Europe is the PyPSA-Eur
// OSM network (grid-osm-v1, ODbL) and the powerplantmatching fleet (fleet-ppm-v1). The rest of Europe is
// the GridKit extract of the ENTSO-E map and powerplantmatching (scripts/build_europe_grid.py): those
// features have a `src`, and their routes are indicative.
// Belgium itself stays on the Belgium layers (Elia data), so these files skip it, except the lines across
// the border. Every operator has the same colour (user request, 2026-12-24).
import type { MapEvent } from "@grideye/shared";
import type { ExpressionSpecification } from "maplibre-gl";
import { useMemo } from "react";
import { Layer, Source } from "react-map-gl/maplibre";
import type { LayerToggles, SimulationMode } from "./belgium-grid-layers";
import { SLOT } from "./layer-order";
import { eventImageId, MARK_PLACEMENT, plantLayerIds, plantLayers } from "./map-symbols";
import {
  DASH,
  LINE_WIDTH,
  MARK,
  MARK_ICON_SIZE,
  mapPalette,
  NODE_RADIUS,
  NODE_STROKE,
} from "./palette";

export const EUROPE_GRID_ATTRIBUTION =
  "Grid: © OpenStreetMap (ODbL), PyPSA-Eur, OpenInfraMap, GridKit/ENTSO-E · powerplantmatching, GeoNames (CC BY 4.0)";

/** The fuel of a plant in words, for the panel of a plant. The map has one plant colour. */
export const FUEL_LABELS: Record<string, string> = {
  nuclear: "Nuclear",
  wind_offshore: "Offshore wind",
  hydro: "Hydro",
  gas: "Gas",
  coal: "Coal or lignite",
  oil: "Oil",
  biomass: "Biomass",
  storage: "Pumped storage",
};

const PLANTS = "eu-plants";

/** The ids of the layers that answer a click (map-view.tsx). */
export const EUROPE_LAYER_IDS = {
  lines380: "eu-lines-380",
  lines220: "eu-lines-220",
  hvdc: "eu-hvdc",
  nodes: "eu-nodes",
  projects: "eu-projects",
} as const;
export const EUROPE_PLANT_LAYER_IDS = plantLayerIds(PLANTS);

const not220: ExpressionSpecification = ["!=", ["get", "kv"], 220];
/** 220 kV is the main grid of Ireland and Iceland, so it shows from the first zoom, as 380 kV does. */
const backbone: ExpressionSpecification = [
  "any",
  not220,
  ["in", ["get", "countries"], ["literal", ["IE", "IS"]]],
];
const ROUND = { "line-cap": "round", "line-join": "round" } as const;

/**
 * `simulation`: a simulation is on the map (scenario-layers.tsx). The grid then goes to the light blue,
 * and the plants and the substations hide. With `full` the simulation draws the grid model of the
 * engine, so the AC lines here hide too. The HVDC links stay: the grid model has no HVDC.
 */
export function EuropeGridLayers({
  toggles,
  simulation,
}: {
  toggles: LayerToggles;
  simulation: SimulationMode;
}) {
  const color = useMemo(() => mapPalette(), []);
  const idle = simulation === "off";
  const gridColor = idle ? color.grid : color.gridMinor;
  const ac = simulation === "full" ? "none" : "visible";

  return (
    <>
      {/* Planned lines (TYNDP): straight lines between their end points, so only shown close up */}
      <Source id="eu-projects-src" type="geojson" data="/grid/projects.geojson">
        <Layer
          id={EUROPE_LAYER_IDS.projects}
          type="line"
          beforeId={SLOT.partner}
          minzoom={7}
          layout={{ "line-cap": "butt", visibility: toggles.planned && idle ? "visible" : "none" }}
          paint={{
            "line-color": color.partner,
            "line-width": LINE_WIDTH.planned,
            "line-dasharray": DASH.planned,
          }}
        />
      </Source>

      <Source id="eu-lines-src" type="geojson" data="/grid/lines.geojson">
        <Layer
          id={EUROPE_LAYER_IDS.lines220}
          type="line"
          beforeId={SLOT.grid}
          minzoom={6}
          filter={["!", backbone]}
          layout={{ ...ROUND, visibility: ac }}
          paint={{ "line-color": gridColor, "line-width": LINE_WIDTH.grid220 }}
        />
        <Layer
          id={EUROPE_LAYER_IDS.lines380}
          type="line"
          beforeId={SLOT.grid}
          filter={backbone}
          layout={{ ...ROUND, visibility: ac }}
          paint={{ "line-color": gridColor, "line-width": LINE_WIDTH.grid380 }}
        />
      </Source>

      <Source id="eu-hvdc-src" type="geojson" data="/grid/hvdc.geojson">
        <Layer
          id={EUROPE_LAYER_IDS.hvdc}
          type="line"
          beforeId={SLOT.grid}
          layout={{ "line-cap": "butt", "line-join": "round" }}
          paint={{
            "line-color": gridColor,
            "line-width": LINE_WIDTH.grid380,
            "line-dasharray": DASH.hvdc,
          }}
        />
      </Source>

      <Source id="eu-substations-src" type="geojson" data="/grid/substations.geojson">
        <Layer
          id={EUROPE_LAYER_IDS.nodes}
          type="circle"
          beforeId={SLOT.nodes}
          minzoom={7}
          layout={{ visibility: toggles.substations && idle ? "visible" : "none" }}
          paint={{
            "circle-radius": NODE_RADIUS.grid,
            "circle-color": color.card,
            "circle-stroke-color": gridColor,
            "circle-stroke-width": NODE_STROKE.grid,
          }}
        />
      </Source>

      <Source id="eu-plants-src" type="geojson" data="/grid/plants.geojson">
        {plantLayers({ prefix: PLANTS, tone: "active", visible: toggles.plants && idle })}
      </Source>
    </>
  );
}

// ─── Events ────────────────────────────────────────────────────────────────────────────────────────
// Each active event with a point is a dot (event-radius-v2). Its colour is the action level of the
// event list: Act now (level 3) red, Prepare (level 2) orange, the rest grey. Not a probability
//. The point comes from the reports with a precision, and the map must not show
// a centre as a known site. So an event whose place is a region or a country has a ring around its dot
// ("somewhere in this area"), and the event under the pointer or in the panel shows its area on the
// ground: a circle with the radius of its precision. In v1 every event had its area on the map all the
// time, and the wide circles covered the grid.

/** Radius in km for each place precision of an event. */
export const EVENT_RADIUS_KM: Record<MapEvent["point"]["precision"], number> = {
  exact: 3,
  street: 2,
  city: 10,
  region: 40,
  country: 120,
};

/** The place precision in words, for the panel of an event. */
export const EVENT_PRECISION_LABELS: Record<MapEvent["point"]["precision"], string> = {
  exact: "a named site",
  street: "a street",
  city: "the centre of a city",
  region: "the centre of a region",
  country: "the centre of a country",
};

export type EventLevel = "act_now" | "prepare" | "other";

export function eventLevel(item: Pick<MapEvent, "status" | "relevance">): EventLevel {
  if (item.status !== "active" || item.relevance === null || item.relevance < 2) return "other";
  return item.relevance >= 3 ? "act_now" : "prepare";
}

export const EVENT_LEVEL_LABELS: Record<EventLevel, string> = {
  act_now: "Act now",
  prepare: "Prepare",
  other: "Context",
};

function circle(lon: number, lat: number, km: number, steps = 64): [number, number][] {
  const out: [number, number][] = [];
  const dLat = km / 110.574;
  const dLon = km / (111.32 * Math.cos((lat * Math.PI) / 180));
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * 2 * Math.PI;
    out.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]);
  }
  return out;
}

export const EVENT_LAYER_ID = "ev-dot";

export function EventLayers({
  events,
  visible,
  activeId,
}: {
  events: MapEvent[];
  visible: boolean;
  /** The event under the pointer or in the panel: the map shows its area. */
  activeId: string | null;
}) {
  const color = useMemo(() => mapPalette(), []);

  const dots = useMemo(() => {
    const rank: Record<EventLevel, number> = { other: 0, prepare: 1, act_now: 2 };
    return {
      type: "FeatureCollection" as const,
      // The highest level last, so that it is drawn above the others.
      features: [...events]
        .sort((a, b) => rank[eventLevel(a)] - rank[eventLevel(b)])
        .map((e) => ({
          type: "Feature" as const,
          geometry: { type: "Point" as const, coordinates: [e.point.longitude, e.point.latitude] },
          properties: {
            id: e.id,
            rank: rank[eventLevel(e)],
            // The ring: the place is only a region or a country.
            image: eventImageId(
              eventLevel(e),
              e.point.precision === "region" || e.point.precision === "country",
            ),
          },
        })),
    };
  }, [events]);

  const area = useMemo(() => {
    const active = activeId ? events.find((e) => e.id === activeId) : undefined;
    return {
      type: "FeatureCollection" as const,
      features: active
        ? [
            {
              type: "Feature" as const,
              geometry: {
                type: "LineString" as const,
                coordinates: circle(
                  active.point.longitude,
                  active.point.latitude,
                  EVENT_RADIUS_KM[active.point.precision],
                ),
              },
              properties: { level: eventLevel(active) },
            },
          ]
        : [],
    };
  }, [events, activeId]);

  // Red and orange are weak on the light basemap. The dark edge of the same hue gives the dot, the
  // area of the place their contrast (palette.ts). The dot itself is an image (map-symbols.tsx).
  const levelEdge: ExpressionSpecification = [
    "match",
    ["get", "level"],
    "act_now",
    color.actEdge,
    "prepare",
    color.prepareEdge,
    color.ink,
  ];
  const visibility = visible ? "visible" : "none";

  return (
    <>
      <Source id="ev-area-src" type="geojson" data={area}>
        <Layer
          id="ev-area-halo"
          type="line"
          beforeId={SLOT.marks}
          layout={{ visibility, "line-join": "round" }}
          paint={{ "line-color": color.card, "line-width": 1.5 + 2 * MARK.halo }}
        />
        <Layer
          id="ev-area"
          type="line"
          beforeId={SLOT.marks}
          layout={{ visibility, "line-join": "round" }}
          paint={{ "line-color": levelEdge, "line-width": 1.5 }}
        />
      </Source>
      <Source id="ev-dot-src" type="geojson" data={dots}>
        <Layer
          id={EVENT_LAYER_ID}
          type="symbol"
          beforeId={SLOT.marks}
          layout={{
            visibility,
            "icon-image": ["get", "image"],
            "icon-size": MARK_ICON_SIZE,
            ...MARK_PLACEMENT,
            // The highest level is drawn above the others.
            "symbol-sort-key": ["get", "rank"],
          }}
        />
      </Source>
    </>
  );
}
