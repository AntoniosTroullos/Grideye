"use client";

// The full-size map of the live grid map page (map-style-v3, palette.ts): the Elia Group grid in blue,
// the other operators in grey, and above them the plants, the outages, the events and the weather
// forecast. While a simulation plays (scenario-layers.tsx, map-scenario-v4) the signals hide and the
// grid goes quiet. This file owns the map, the order of the layers (layer-order.tsx) and the panel text
// of a clicked mark.
import "maplibre-gl/dist/maplibre-gl.css";

import type { MapEvent, OutageMapResponse } from "@grideye/shared";
import * as maplibregl from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import Map, {
  AttributionControl,
  NavigationControl,
  ScaleControl,
  type MapProps,
  useMap,
} from "react-map-gl/maplibre";
import { Confidence } from "@/components/confidence";
import { formatCount } from "@/lib/format";
import type { WeatherItem } from "@/lib/queries/weather";
import {
  BELGIUM_LAYER_IDS,
  BELGIUM_PLANT_LAYER_IDS,
  type BelgiumGridData,
  BelgiumGridLayers,
  type CameraTarget,
  type InspectedAsset,
  type LayerToggles,
  MapCameraController,
  plantStatusLabel,
  type SimulationMode,
} from "./belgium-grid-layers";
import { BASEMAP_STYLE, BELGIUM_BOUNDS, MAP_ID } from "./config";
import { lengthPx } from "./css-length";
import {
  EUROPE_GRID_ATTRIBUTION,
  EUROPE_LAYER_IDS,
  EUROPE_PLANT_LAYER_IDS,
  EVENT_LAYER_ID,
  EVENT_LEVEL_LABELS,
  EVENT_PRECISION_LABELS,
  EVENT_RADIUS_KM,
  EuropeGridLayers,
  EventLayers,
  eventLevel,
  FUEL_LABELS,
} from "./europe-grid-layers";
import { LayerSlots } from "./layer-order";
import { mapMemory, rememberView } from "./map-memory";
import { MapSymbols } from "./map-symbols";
import { inspectOutage, OUTAGE_LAYER_IDS, OutageLayers } from "./outage-layers";
import type { PlaybackClock } from "./playback";
import { inspectSimulation, ScenarioLayers, SIM_LAYER_IDS } from "./scenario-layers";
import type { SimulationScenario } from "./scenario-model";
import { inspectWeather, WEATHER_LAYER_ID, WeatherLayers } from "./weather-layers";

maplibregl.setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href);

const [WEST, SOUTH, EAST, NORTH] = BELGIUM_BOUNDS;
const BELGIUM_AREA: [number, number, number, number] = [WEST, SOUTH, EAST, NORTH];
const FIT_PADDING = 36;

const INITIAL_VIEW: NonNullable<MapProps["initialViewState"]> = {
  bounds: BELGIUM_AREA,
  fitBoundsOptions: { padding: FIT_PADDING },
};

function SidebarPadding({ cover }: { cover: string }) {
  const { current } = useMap();
  // The cover that the padding has now. The effect changes the map only when the cover changes: a
  // second run with the same cover (Strict Mode) must not stop a camera move with a jump.
  const appliedCover = useRef<string | null>(null);

  useEffect(() => {
    const map = current?.getMap();
    if (!map || appliedCover.current === cover) return;
    const first = appliedCover.current === null;
    appliedCover.current = cover;
    const container = map.getContainer();

    if (first) {
      const saved = mapMemory.view;
      if (!saved) {
        const { top = 0, right = 0, bottom = 0 } = map.getPadding();
        map.setPadding({ top, right, bottom, left: lengthPx(container, cover) });
        map.fitBounds(BELGIUM_AREA, {
          padding: { top: 76, bottom: 36, left: 32, right: 32 },
          duration: 0,
        });
        return;
      }
      // A new map after a visit to another page: it shows the view that the person left. The
      // step below then keeps that view in place if the sidebar has a different width now.
      map.jumpTo(saved);
    }

    const { top = 0, right = 0, bottom = 0 } = map.getPadding();
    const padding = { top, right, bottom, left: lengthPx(container, cover) };
    const width = container.clientWidth - padding.left - padding.right;
    const height = container.clientHeight - padding.top - padding.bottom;
    const center = map.unproject([padding.left + width / 2, padding.top + height / 2]);
    map.jumpTo({ center, padding });
  }, [current, cover]);

  return null;
}

/**
 * "Show on map" of an Emergency toast (emergency-toasts.tsx): the camera goes to the event and its panel
 * opens, one time for each request. A new event comes with the next answer of the map events, so the
 * effect waits for it. Reduced motion: a jump, no flight.
 */
function EventFocus({
  eventId,
  eventById,
  onInspectAsset,
  onDone,
}: {
  eventId: string | null;
  eventById: globalThis.Map<string, MapEvent>;
  onInspectAsset: (asset: InspectedAsset | null) => void;
  onDone: () => void;
}) {
  const { current } = useMap();

  useEffect(() => {
    if (!eventId) return;
    const found = eventById.get(eventId);
    const map = current?.getMap();
    if (!found || !map) return;
    onDone();
    onInspectAsset(inspectEvent(found));
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    map.flyTo({
      center: [found.point.longitude, found.point.latitude],
      zoom: Math.max(map.getZoom(), 10),
      duration: reduce ? 0 : 1200,
    });
  }, [eventId, eventById, current, onInspectAsset, onDone]);

  return null;
}

type Props = Record<string, unknown>;

const text = (value: unknown, fallback = ""): string =>
  value === null || value === undefined || value === "" ? fallback : String(value);
const mw = (value: unknown): string => `${formatCount(Math.round(Number(value ?? 0)))} MW`;
const OSM_GRID = "OpenStreetMap (ODbL) · PyPSA-Eur";
const OSM_TILES = "OpenStreetMap (ODbL) · OpenInfraMap";
const GRIDKIT = "GridKit extract of the ENTSO-E grid map (reference data)";
/** The lines, stations and cables outside Central Europe (`src: gridkit`, grid-layers-v4). */
const GRIDKIT_EUROPE =
  "GridKit extract of the ENTSO-E grid map (CC BY 4.0), state of 2022. The route is indicative.";
/** The source of a feature of the Europe layers. */
const gridSource = (p: Props): string => (p.src === "gridkit" ? GRIDKIT_EUROPE : OSM_GRID);
/** The rating of a line. The ENTSO-E map gives the circuits, not the MVA. */
function rating(p: Props): string {
  const circuits = `${text(p.circuits, "1")} circuit${Number(p.circuits ?? 1) === 1 ? "" : "s"}`;
  return p.mva == null
    ? `Not given, ${circuits}`
    : `${formatCount(Math.round(Number(p.mva)))} MVA, ${circuits}`;
}
/** The grid that a simulation draws: the grid model of the engine (`ptdf-gridkit-v1`). */
const MODEL_GRID_ATTRIBUTION = "Simulation grid: GridKit extract of the ENTSO-E map (CC BY 4.0)";

/** The panel of an event: our headline and summary, the place with its precision, the confidence. */
function inspectEvent(event: MapEvent): InspectedAsset {
  const level = eventLevel(event);
  const place = event.point.name ?? event.placeName ?? event.country ?? "Place not named";
  // A staged demo event is synthetic data: the panel says so.
  const synthetic = event.dataOrigin === "synthetic";
  return {
    kind: `Event · ${EVENT_LEVEL_LABELS[level]}`,
    name: event.headline ?? event.title,
    text: event.summary ?? undefined,
    level: level === "act_now" ? "critical" : level === "prepare" ? "warning" : undefined,
    facts: [
      ...(synthetic
        ? [{ label: "Data", value: "Synthetic: a staged demo event, not a real incident" }]
        : []),
      {
        label: "Place",
        value: `${place} · ${EVENT_PRECISION_LABELS[event.point.precision]}, about ${EVENT_RADIUS_KM[event.point.precision]} km`,
      },
      {
        label: "Confidence",
        value: (
          <Confidence
            value={event.confidence}
            evidenceStatus={event.evidenceStatus}
            sourceCount={event.sourceCount}
          />
        ),
      },
    ],
    source: synthetic
      ? "This event, its place and its text are made for a demonstration."
      : event.point.basis === "actor_seat"
        ? "The point is the seat of the organization that acted. It is not a measured place."
        : "The point is the place that the reports name. It is not a measured place.",
    actions: [
      { label: "Make scenarios", href: `/operations/scenarios/new?event=${event.id}` },
      { label: "Event list", href: "/monitoring/events" },
    ],
    eventId: event.id,
  };
}

/** The panel of a grid asset, from the layer of the clicked feature and its properties. */
function inspectGrid(layerId: string, p: Props): InspectedAsset | null {
  const be = BELGIUM_LAYER_IDS;
  const eu = EUROPE_LAYER_IDS;

  if (BELGIUM_PLANT_LAYER_IDS.includes(layerId)) {
    return {
      kind: `Plant · ${text(p.fuel, "Other")}`,
      name: text(p.name, "Plant"),
      facts: [
        { label: "Capacity", value: mw(p.mw) },
        { label: "Operator", value: text(p.operator, "Not given") },
        { label: "Connection", value: text(p.gridLevel, "Not given") },
        { label: "Status", value: plantStatusLabel(text(p.status)) },
      ],
      source: "Belgian generation fleet of 2026 (reference list)",
    };
  }
  if (
    EUROPE_PLANT_LAYER_IDS.group.includes(layerId) ||
    EUROPE_PLANT_LAYER_IDS.partner.includes(layerId)
  ) {
    return {
      kind: `Plant · ${FUEL_LABELS[text(p.fuel)] ?? text(p.fuel, "Other")}`,
      name: text(p.name, "Plant"),
      facts: [
        { label: "Capacity", value: mw(p.mw) },
        { label: "Grid operator", value: text(p.tso, text(p.country, "Not given")) },
      ],
      source: "powerplantmatching (CC BY 4.0), reference data",
    };
  }

  if (layerId === be.substations) {
    const kind = text(p.symbol, "Substation");
    return {
      kind: kind === "Substation" ? "Substation" : `Substation · ${kind}`,
      name: text(p.name, "Substation"),
      facts: [
        { label: "Voltage", value: `${text(p.kv, "380")} kV` },
        { label: "Operator", value: text(p.operator, "Elia") },
      ],
      source: GRIDKIT,
    };
  }
  if (layerId === be.minorNodes) {
    return {
      kind: "Substation",
      name: text(p.name, text(p.ref, "Substation")),
      facts: [
        { label: "Voltage", value: p.voltage ? `${text(p.voltage)} kV` : "Not given" },
        { label: "Operator", value: text(p.operator, "Not given") },
      ],
      source: OSM_TILES,
    };
  }
  if (layerId === eu.groupNodes || layerId === eu.partnerNodes) {
    return {
      kind: "Substation",
      name: text(p.name, "Substation"),
      facts: [
        { label: "Voltage", value: `${text(p.kv)} kV` },
        { label: "Operator", value: text(p.tso, text(p.country, "Not given")) },
      ],
      source: gridSource(p),
    };
  }

  if (layerId === eu.groupHvdc || layerId === eu.partnerHvdc) {
    return {
      kind: "HVDC link",
      name: text(p.name, "HVDC link"),
      facts: [
        { label: "Capacity", value: mw(p.mw) },
        { label: "Length", value: `${text(p.km, "?")} km` },
        { label: "Operators", value: text(p.operators, "Not given") },
      ],
      source: gridSource(p),
    };
  }
  if (layerId === eu.projects) {
    return {
      kind: "Planned line",
      name: `TYNDP project ${text(p.id).replace("TYNDP2020_", "")}`,
      facts: [
        { label: "Voltage", value: p.kv ? `${text(p.kv)} kV` : "HVDC" },
        { label: "Status", value: text(p.status, "planned").replaceAll("_", " ") },
        { label: "Planned year", value: text(p.year, "Not given") },
      ],
      source: "TYNDP 2020 via PyPSA-Eur (CC BY 4.0)",
    };
  }
  if (
    layerId === eu.group380 ||
    layerId === eu.group220 ||
    layerId === eu.partner380 ||
    layerId === eu.partner220
  ) {
    const from = text(p.from);
    const to = text(p.to);
    return {
      kind: `${p.tie ? "Cross-border line" : "Line"} · ${text(p.kv)} kV`,
      name: from && to ? `${from} – ${to}` : "Transmission line",
      facts: [
        { label: "Operator", value: text(p.tso, text(p.countries, "Not given")) },
        { label: "Rating", value: rating(p) },
        { label: "Length", value: `${text(p.km, "?")} km` },
      ],
      source: gridSource(p),
    };
  }
  if (layerId === be.lines380 || layerId === be.lines220 || layerId === be.planned) {
    return {
      kind: `${layerId === be.planned ? "Line in construction" : "Line"} · ${text(p.kv)} kV`,
      name: text(p.name, "Transmission line"),
      facts: [
        { label: "Operator", value: text(p.operator, "Elia") },
        { label: "Circuits", value: text(p.circuits, "1") },
        { label: "Length", value: `${text(p.km, "?")} km` },
      ],
      source: GRIDKIT,
    };
  }
  if (layerId === be.minor150 || layerId === be.minor70) {
    return {
      kind: p.voltage ? `Line · ${text(p.voltage)} kV` : "Line",
      name: text(p.name, text(p.ref, "Line")),
      facts: [{ label: "Operator", value: text(p.operator, "Not given") }],
      source: OSM_TILES,
    };
  }
  return null;
}

export default function MapView({
  cover,
  grid,
  toggles,
  simulating,
  scenario,
  clock,
  recentre,
  cameraTarget,
  onInspectAsset,
  selectedEventId,
  focusEventId,
  onFocusDone,
  events,
  weather,
  outages,
}: {
  cover: string;
  grid: BelgiumGridData | undefined;
  toggles: LayerToggles;
  /** A simulation is on the map (also while its data loads). */
  simulating: boolean;
  /** The simulation with all its data, or null. */
  scenario: SimulationScenario | null;
  clock: PlaybackClock;
  /** Counts up when a person asks for the view of the chapter again. */
  recentre: number;
  cameraTarget: CameraTarget | null;
  onInspectAsset: (asset: InspectedAsset | null) => void;
  /** The event of the open panel: the map shows its area. */
  selectedEventId: string | null;
  /** An event to show ("Show on map" of an Emergency toast), until `onFocusDone`. */
  focusEventId: string | null;
  onFocusDone: () => void;
  events: MapEvent[];
  weather: WeatherItem[];
  /** The outages (ENTSO-E, Elia Open Data) of the time now (outage-layer-v2), or undefined before they load. */
  outages: OutageMapResponse | undefined;
}) {
  const idle = !simulating;
  const simulation: SimulationMode = idle ? "off" : scenario?.fullGrid ? "full" : "context";
  // `Map` is the map component here, so the lookup tables use `globalThis.Map`.
  const eventById = useMemo(
    () => new globalThis.Map(events.map((item) => [item.id, item])),
    [events],
  );
  const weatherById = useMemo(
    () => new globalThis.Map(weather.map((item) => [item.id, item])),
    [weather],
  );
  const outageById = useMemo(
    () => new globalThis.Map((outages?.items ?? []).map((item) => [item.id, item])),
    [outages],
  );

  // The pointer is on a mark that answers a click, and the event under it (the map shows its area).
  const [hovering, setHovering] = useState(false);
  const [hoverEventId, setHoverEventId] = useState<string | null>(null);

  // The layers that answer a click, the marks first: a mark wins over the line under it.
  const layers = useMemo(() => {
    const signals: string[] = [];
    if (idle && toggles.events) signals.push(EVENT_LAYER_ID);
    if (idle && toggles.weather) signals.push(WEATHER_LAYER_ID);
    if (idle && toggles.outages) signals.push(OUTAGE_LAYER_IDS.rings, OUTAGE_LAYER_IDS.lines);

    const assets: string[] = [];
    if (!idle) {
      // A simulation: its marks and its lines, then the HVDC links of the map.
      assets.push(
        SIM_LAYER_IDS.cutOff,
        `${SIM_LAYER_IDS.plants}-lost`,
        SIM_LAYER_IDS.plants,
        SIM_LAYER_IDS.out,
        SIM_LAYER_IDS.story,
        SIM_LAYER_IDS.group,
        SIM_LAYER_IDS.partner,
        EUROPE_LAYER_IDS.groupHvdc,
      );
      if (simulation === "context") {
        assets.push(
          BELGIUM_LAYER_IDS.lines380,
          BELGIUM_LAYER_IDS.lines220,
          EUROPE_LAYER_IDS.group380,
          EUROPE_LAYER_IDS.group220,
        );
      }
      if (toggles.partnerGrid) assets.push(EUROPE_LAYER_IDS.partnerHvdc);
      return { signals, assets, all: assets };
    }
    if (toggles.plants) {
      assets.push(...BELGIUM_PLANT_LAYER_IDS, ...EUROPE_PLANT_LAYER_IDS.group);
      if (toggles.partnerGrid) assets.push(...EUROPE_PLANT_LAYER_IDS.partner);
    }
    if (toggles.substations) {
      assets.push(BELGIUM_LAYER_IDS.substations, EUROPE_LAYER_IDS.groupNodes);
      if (toggles.lowerVoltage) assets.push(BELGIUM_LAYER_IDS.minorNodes);
      if (toggles.partnerGrid) assets.push(EUROPE_LAYER_IDS.partnerNodes);
    }
    assets.push(
      BELGIUM_LAYER_IDS.lines380,
      BELGIUM_LAYER_IDS.lines220,
      EUROPE_LAYER_IDS.groupHvdc,
      EUROPE_LAYER_IDS.group380,
      EUROPE_LAYER_IDS.group220,
    );
    if (toggles.lowerVoltage) assets.push(BELGIUM_LAYER_IDS.minor150, BELGIUM_LAYER_IDS.minor70);
    if (toggles.partnerGrid) {
      assets.push(
        EUROPE_LAYER_IDS.partnerHvdc,
        EUROPE_LAYER_IDS.partner380,
        EUROPE_LAYER_IDS.partner220,
      );
    }
    if (toggles.planned) assets.push(BELGIUM_LAYER_IDS.planned, EUROPE_LAYER_IDS.projects);
    return { signals, assets, all: [...signals, ...assets] };
  }, [idle, simulation, toggles]);

  return (
    <Map
      id={MAP_ID}
      mapLib={maplibregl}
      initialViewState={INITIAL_VIEW}
      mapStyle={BASEMAP_STYLE}
      minZoom={2}
      maxZoom={18}
      dragRotate={false}
      pitchWithRotate={false}
      touchPitch={false}
      maxPitch={0}
      attributionControl={false}
      onLoad={(event) => event.target.touchZoomRotate.disableRotation()}
      onMoveEnd={(event) => rememberView(event.target)}
      interactiveLayerIds={layers.all}
      cursor={hovering ? "pointer" : undefined}
      onMouseMove={(event) => {
        const feats = event.features ?? [];
        setHovering(feats.length > 0);
        const hit = feats.find((f) => f.layer?.id === EVENT_LAYER_ID);
        setHoverEventId(hit ? text(hit.properties?.id) : null);
      }}
      onMouseLeave={() => {
        setHovering(false);
        setHoverEventId(null);
      }}
      onClick={(event) => {
        const feats = event.features ?? [];
        const hitOf = (ids: string[]) => {
          for (const id of ids) {
            const hit = feats.find((f) => f.layer?.id === id);
            if (hit) return hit;
          }
          return undefined;
        };

        // A signal (an event, a forecast, an outage) wins over the grid under it.
        const signal = hitOf(layers.signals);
        if (signal) {
          const id = text(signal.properties?.id);
          const layerId = signal.layer?.id;
          const found =
            layerId === EVENT_LAYER_ID
              ? eventById.get(id)
              : layerId === WEATHER_LAYER_ID
                ? weatherById.get(id)
                : undefined;
          if (layerId === EVENT_LAYER_ID && found && "point" in found) {
            onInspectAsset(inspectEvent(found));
            return;
          }
          if (layerId === WEATHER_LAYER_ID && found && "pct" in found) {
            onInspectAsset(inspectWeather(found));
            return;
          }
          const outage = outageById.get(id);
          if (outage && outages) {
            onInspectAsset(inspectOutage(outage, outages));
            return;
          }
        }

        const asset = hitOf(layers.assets);
        const layerId = asset?.layer?.id;
        const props = (asset?.properties ?? {}) as Props;
        onInspectAsset(
          asset && layerId
            ? (inspectSimulation(layerId, props) ?? inspectGrid(layerId, props))
            : null,
        );
      }}
      style={{ position: "absolute", inset: 0 }}
    >
      <SidebarPadding cover={cover} />
      <MapCameraController cameraTarget={cameraTarget} hasPanel={!idle} />
      <EventFocus
        eventId={idle ? focusEventId : null}
        eventById={eventById}
        onInspectAsset={onInspectAsset}
        onDone={onFocusDone}
      />
      <MapSymbols />
      <LayerSlots>
        <EuropeGridLayers toggles={toggles} simulation={simulation} />
        <BelgiumGridLayers grid={grid} toggles={toggles} simulation={simulation} />
        {scenario ? (
          <ScenarioLayers key={scenario.id} scenario={scenario} clock={clock} recentre={recentre} />
        ) : null}
        <OutageLayers items={outages?.items ?? []} visible={toggles.outages && idle} />
        <WeatherLayers items={weather} visible={toggles.weather && idle} />
        <EventLayers
          events={events}
          visible={toggles.events && idle}
          activeId={hoverEventId ?? selectedEventId}
        />
      </LayerSlots>
      <AttributionControl
        compact
        position="bottom-right"
        customAttribution={[
          EUROPE_GRID_ATTRIBUTION,
          ...(scenario?.fullGrid ? [MODEL_GRID_ATTRIBUTION] : []),
          ...(toggles.outages && outages && idle ? [outages.attribution] : []),
        ]}
      />
      <NavigationControl position="bottom-right" showCompass={false} />
      <ScaleControl position="bottom-right" unit="metric" />
    </Map>
  );
}
