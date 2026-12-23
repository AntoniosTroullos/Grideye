"use client";

// The simulation on the live map: what the map draws while a stored
// engine run plays. Every state is a function of the time of the playback clock (playback.ts), so a
// person can pause, go back and drag the playhead.
//
// What a person sees, in the style of the map (palette.ts: one hue for one meaning, shapes and no icons):
// - the grid model of the engine as quiet lines: light blue for Elia Group, grey for the other
//   operators. The engine calculates on this grid, so the simulation draws it in place of the grid
//   layers of the map;
// - the lines of the story, strong, with white dashes that move in the direction of the power flow.
//   Blue is a line in its limits; orange is a line to watch (above 70 % of its rating, or with a
//   reduced rating); red is a line above its rating. A red dashed line is out of service;
// - a red dot: a substation that is out of service. An orange hollow dot: a substation that the event
//   cuts off from the 220-380 kV grid;
// - an ink square: a plant that the event takes away (hollow) or that replaces lost power;
// - in the market chapter: one violet link for each border of the zonal market model, with dashes in the
//   direction of the flow of the hour, and the price of each zone. Violet is model output that is not
//   a part of the grid.
// The new state of the lines starts at the asset and goes out by distance. This order is a display rule,
// so that a person sees how far the event reaches. It is not a time model: a load flow has no time.
import type { ExpressionSpecification } from "maplibre-gl";
import { useEffect, useMemo, useRef } from "react";
import { Layer, Marker, Source, useMap } from "react-map-gl/maplibre";
import type { InspectedAsset } from "./belgium-grid-layers";
import { lengthPx } from "./css-length";
import { LabelPlacement, type LabelPlace, PlacedLabel } from "./label-placement";
import { SLOT } from "./layer-order";
import { SIM_PLANT_IMAGE, MARK_PLACEMENT } from "./map-symbols";
import { MARK, MARK_ICON_SIZE, mapPalette } from "./palette";
import { easeInOut, easeOut, inSteps, type PlaybackClock, usePlayback } from "./playback";
import { frequencyAt } from "./scenario-charts";
import { countryTitle, formatEur, formatMw, formatMwChange, formatPct } from "./scenario-format";
import {
  type Bounds,
  type ChapterId,
  chapterIndexAt,
  FLOW_TWEEN_MS,
  type MarketLink,
  type MarketZone,
  marketHourAt,
  PLANT_ENTER_MS,
  type SimLine,
  type SimulationScenario,
  startOf,
} from "./scenario-model";

/** The asset fails this long after the start of the event chapter: a person first sees it in service. */
const EVENT_DELAY_MS = 700;
/** Steps of the wave of new flows: enough for a smooth move, with few paints. */
const WAVE_STEPS = 30;

/** The ids of the simulation layers that answer a click (map-view.tsx). */
export const SIM_LAYER_IDS = {
  story: "sim-story",
  out: "sim-out",
  group: "sim-ctx-group",
  partner: "sim-ctx-partner",
  cutOff: "sim-cutoff",
  plants: "sim-plants",
} as const;
const FLOW_DASH_LAYER = "sim-flow-dash";
const MARKET_DASH_LAYER = "sim-market-dash";

// ─── Line widths and dashes ─────────────────────────────────────────────────────────────────────

/** A width by zoom and voltage: `[zoom, px at 380 kV, px at 220 kV]` for each stop. */
function widthByKv(stops: [number, number, number][]): ExpressionSpecification {
  const expression: unknown[] = ["interpolate", ["linear"], ["zoom"]];
  for (const [zoom, w380, w220] of stops) {
    expression.push(zoom, ["case", ["<", ["get", "kv"], 300], w220, w380]);
  }
  return expression as ExpressionSpecification;
}

const WIDTH = {
  group: widthByKv([
    [5, 1.1, 0.7],
    [8, 1.9, 1.2],
    [11, 3, 2],
  ]),
  partner: widthByKv([
    [5, 0.7, 0.4],
    [8, 1.2, 0.8],
    [11, 2, 1.3],
  ]),
  story: widthByKv([
    [5, 3, 2.4],
    [8, 4.4, 3.6],
    [11, 6, 5],
  ]),
  casing: widthByKv([
    [5, 5.4, 4.8],
    [8, 7, 6.2],
    [11, 9, 8],
  ]),
  dash: widthByKv([
    [5, 1.3, 1.1],
    [8, 1.9, 1.6],
    [11, 2.6, 2.2],
  ]),
};

/** The moving dash of a flow: a short dash and a long gap, in widths of the dash line. */
const FLOW_DASH = { dash: 2.4, gap: 8.6, steps: 44, stepMs: 40 };

/**
 * The dash patterns of one period: pattern `i` starts the dash `i / steps` of a period later, so the
 * dashes move along the line, from its first point to its last.
 */
function dashSequence(dash: number, gap: number, steps: number): number[][] {
  const period = dash + gap;
  return Array.from({ length: steps }, (_, i) => {
    const offset = (i / steps) * period;
    return offset <= gap ? [0, offset, dash, gap - offset] : [offset - gap, gap, period - offset];
  });
}
const FLOW_SEQUENCE = dashSequence(FLOW_DASH.dash, FLOW_DASH.gap, FLOW_DASH.steps);

/** Moves the dashes of the flow layers. The motion says the direction, so it also runs in a pause. */
function FlowMotion() {
  const { current } = useMap();
  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    let last = 0;
    let step = 0;
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      if (now - last < FLOW_DASH.stepMs) return;
      last = now;
      step = (step + 1) % FLOW_SEQUENCE.length;
      try {
        for (const id of [FLOW_DASH_LAYER, MARKET_DASH_LAYER]) {
          if (map.getLayer(id)) map.setPaintProperty(id, "line-dasharray", FLOW_SEQUENCE[step]);
        }
      } catch {
        // The map is removed (the page is hidden): the next effect starts the motion again.
      }
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [current]);
  return null;
}

// ─── Camera ─────────────────────────────────────────────────────────────────────────────────────

/** The view of each chapter. */
function viewOf(scenario: SimulationScenario, chapter: ChapterId): Bounds {
  if (chapter === "market") return scenario.bounds.market;
  if (chapter === "flows" || chapter === "result") return scenario.bounds.reach;
  return scenario.bounds.focus;
}

/**
 * Moves the camera to the view of each chapter. After a person moves the map, the camera stays: the
 * button "Show the area" of the timeline (`recentre`) gives the view of the chapter back.
 */
function SimulationCamera({
  scenario,
  clock,
  recentre,
}: {
  scenario: SimulationScenario;
  clock: PlaybackClock;
  recentre: number;
}) {
  const { current } = useMap();
  const chapters = scenario.chapters;
  const chapter = usePlayback(
    clock,
    (c) => chapters[chapterIndexAt(chapters, c.t)]?.id ?? "before",
  );
  const moved = useRef(false);
  const seen = useRef({ id: "", recentre: -1 });

  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    // MapLibre shows the attribution open until a person moves the map. Here it would cover the map
    // above the timeline, so a simulation closes it to its button, as the first move does.
    const attribution = map.getContainer().querySelector(".maplibregl-ctrl-attrib");
    attribution?.classList.remove("maplibregl-compact-show");
    attribution?.removeAttribute("open");
    const onMove = (event: { originalEvent?: unknown }) => {
      if (event.originalEvent) moved.current = true;
    };
    map.on("movestart", onMove);
    return () => {
      map.off("movestart", onMove);
    };
  }, [current]);

  useEffect(() => {
    const map = current?.getMap();
    if (!map) return;
    // A new scenario, or the button: the camera follows the chapters again.
    if (seen.current.id !== scenario.id || seen.current.recentre !== recentre) {
      seen.current = { id: scenario.id, recentre };
      moved.current = false;
    }
    if (moved.current) return;
    const container = map.getContainer();
    const wide = container.clientWidth >= 768;
    const [west, south, east, north] = viewOf(scenario, chapter);
    map.fitBounds(
      [
        [west, south],
        [east, north],
      ],
      {
        padding: {
          top: 76,
          left: 40,
          // The panel at the right and the timeline at the bottom cover the map.
          right: wide ? lengthPx(container, "var(--sim-panel-w)") + 40 : 40,
          bottom: lengthPx(container, "var(--sim-timeline-h)") + 44,
        },
        maxZoom: 9.6,
        duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1500,
        essential: true,
      },
    );
  }, [current, scenario, chapter, recentre]);

  return null;
}

// ─── Labels (HTML) ──────────────────────────────────────────────────────────────────────────────

const CHIP =
  "pointer-events-none rounded-md border border-border-strong bg-card px-2 py-1 text-[11px] leading-tight whitespace-nowrap text-foreground shadow-sm";
/** The places of a label next to its point, in order (label-placement.tsx). */
const NEXT_TO: LabelPlace[] = ["below", "above", "right", "left"];
/** The places of a label on its point: on it, else above or below it. */
const ON_POINT: LabelPlace[] = ["center", "above", "below"];
/** A label comes in with a short fade from a 2 px blur, and no move. */
const ENTER =
  "transition-[opacity,filter] duration-300 ease-out-strong starting:opacity-0 starting:blur-[2px] motion-reduce:starting:blur-none";

function Dot({ tone }: { tone: "critical" | "warning" | "grid" | "model" }) {
  const colour =
    tone === "critical"
      ? "bg-critical"
      : tone === "warning"
        ? "bg-warning"
        : tone === "model"
          ? "bg-model"
          : "bg-map-grid";
  return <span aria-hidden="true" className={`size-1.5 shrink-0 rounded-full ${colour}`} />;
}

/** The asset of the event: its name, and what the event does to it. */
function AssetLabel({
  scenario,
  clock,
  failed,
}: {
  scenario: SimulationScenario;
  clock: PlaybackClock;
  failed: boolean;
}) {
  const { asset, result } = scenario;
  const frequency = result.load_flow?.frequency ?? null;
  const from = startOf(scenario, "frequency");
  const until = startOf(scenario, "flows");
  // In the frequency chapter the label shows the frequency of the playhead (the engine curve).
  const hz = usePlayback(clock, (c) => {
    if (!frequency || c.t < from || c.t >= until || until <= from) return null;
    const last = frequency.timeline[frequency.timeline.length - 1];
    if (!last) return null;
    // The chapter plays the curve on a square-root time scale, as the chart of the panel does.
    const seconds = ((c.t - from) / (until - from)) ** 2 * last.t_s;
    return frequencyAt(frequency.timeline, seconds).toFixed(3);
  });
  const ring = asset.kind !== "country" && asset.kind !== "area";

  return (
    <Marker longitude={asset.point[0]} latitude={asset.point[1]} anchor="center">
      <div className="pointer-events-none relative size-0">
        {/* The moment of the event: two rings that grow one time from the asset. */}
        {failed && ring ? (
          <>
            <span aria-hidden="true" className="sim-shock" />
            <span aria-hidden="true" className="sim-shock sim-shock-late" />
          </>
        ) : null}
        {/* Always above its point, and placed first: the other labels give way to it. */}
        <PlacedLabel point={asset.point} places={["above"]} gap={14} priority={0}>
          <div className={`${CHIP} px-2.5 py-1.5`}>
            <div className="text-[10px] text-muted-foreground">{asset.kindLabel}</div>
            <div className="max-w-56 truncate text-xs font-semibold">{asset.name}</div>
            {failed ? (
              <div key="what" className={`mt-0.5 flex items-center gap-1.5 ${ENTER}`}>
                <Dot tone="critical" />
                <span className="tabular-nums">{hz !== null ? `${hz} Hz` : asset.what}</span>
              </div>
            ) : (
              <div key="ok" className="mt-0.5 text-muted-foreground">
                {asset.idle}
              </div>
            )}
          </div>
        </PlacedLabel>
      </div>
    </Marker>
  );
}

/** The loading of a line, from its base value to its risk value while the new flows come in. */
function LineLabel({
  line,
  clock,
  from,
  priority,
}: {
  line: SimLine;
  clock: PlaybackClock;
  from: number;
  priority: number;
}) {
  const hot = line.state === "overload" || line.state === "watch" || line.state === "derated";
  const [base, risk] = hot
    ? [line.basePct, line.riskPct]
    : [Math.abs(line.baseMw), Math.abs(line.riskMw)];
  const now = usePlayback(clock, (c) =>
    Math.round(base + (risk - base) * easeInOut((c.t - from) / FLOW_TWEEN_MS)),
  );
  const show = (value: number) => (hot ? formatPct(value) : formatMw(value));
  return (
    // Below its point first: the label of the asset is above its point, so the two do not cover each
    // other when the line is at the asset.
    <Marker longitude={line.mid[0]} latitude={line.mid[1]} anchor="center">
      <PlacedLabel point={line.mid} places={NEXT_TO} gap={7} priority={priority}>
        <div className={`${CHIP} ${ENTER} flex items-center gap-1.5`}>
          <Dot tone={line.state === "overload" ? "critical" : hot ? "warning" : "grid"} />
          <span className="text-muted-foreground tabular-nums">{show(Math.round(base))}</span>
          <span aria-hidden="true" className="text-muted-foreground">
            →
          </span>
          <span className="font-semibold tabular-nums">{show(now)}</span>
        </div>
      </PlacedLabel>
    </Marker>
  );
}

/** The price and the exchange of one zone of the market model at the hour of the playhead. */
function ZoneLabel({
  zone,
  clock,
  scenario,
  priority,
}: {
  zone: MarketZone;
  clock: PlaybackClock;
  scenario: SimulationScenario;
  priority: number;
}) {
  const hour = usePlayback(clock, (c) => marketHourAt(scenario, c.t) ?? -1);
  if (hour < 0) return null;
  const price = zone.riskPrice?.[hour];
  const base = zone.basePrice?.[hour];
  const change = price !== undefined && base !== undefined ? price - base : null;
  const exchange = zone.riskImport[hour] ?? 0;
  return (
    <Marker longitude={zone.point[0]} latitude={zone.point[1]} anchor="center">
      <PlacedLabel point={zone.point} places={ON_POINT} gap={10} priority={priority}>
        <div className={`${CHIP} ${ENTER} px-2.5 py-1.5`}>
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-xs font-semibold">{countryTitle(zone.zone)}</span>
            {price !== undefined ? (
              <span className="font-semibold tabular-nums">{formatEur(price)}/MWh</span>
            ) : null}
          </div>
          <div className="mt-0.5 flex items-center gap-1.5 text-muted-foreground tabular-nums">
            {change !== null && Math.abs(change) >= 0.05 ? (
              <>
                <Dot tone="model" />
                <span className="text-foreground">
                  {change > 0 ? "+" : "−"}
                  {formatEur(Math.abs(change)).replace("EUR ", "")}
                </span>
                <span>·</span>
              </>
            ) : null}
            <span>
              {exchange >= 0 ? "imports" : "exports"} {formatMw(Math.abs(exchange))}
            </span>
          </div>
        </div>
      </PlacedLabel>
    </Marker>
  );
}

// ─── Market links ───────────────────────────────────────────────────────────────────────────────

/** The borders of the market model at the hour of the playhead: a line in the direction of the flow. */
function MarketLinks({
  links,
  clock,
  scenario,
}: {
  links: MarketLink[];
  clock: PlaybackClock;
  scenario: SimulationScenario;
}) {
  const color = useMemo(() => mapPalette(), []);
  const hour = usePlayback(clock, (c) => marketHourAt(scenario, c.t) ?? -1);
  const data = useMemo(
    () => ({
      type: "FeatureCollection" as const,
      features:
        hour < 0
          ? []
          : links.map((link) => {
              const mw = link.risk[hour] ?? 0;
              return {
                type: "Feature" as const,
                geometry: {
                  type: "LineString" as const,
                  coordinates: mw >= 0 ? [link.a, link.b] : [link.b, link.a],
                },
                properties: { key: link.key, label: link.label, mw: Math.abs(mw) },
              };
            }),
    }),
    [links, hour],
  );
  const width: ExpressionSpecification = [
    "interpolate",
    ["linear"],
    ["get", "mw"],
    0,
    1.5,
    1000,
    4,
    4000,
    8,
  ];
  const moving: ExpressionSpecification = [">=", ["get", "mw"], 1];
  return (
    <Source id="sim-market" type="geojson" data={data}>
      <Layer
        id="sim-market-casing"
        type="line"
        beforeId={SLOT.lineMarks}
        layout={{ "line-cap": "round" }}
        paint={{ "line-color": color.card, "line-width": ["+", width, 3] }}
      />
      <Layer
        id="sim-market-line"
        type="line"
        beforeId={SLOT.lineMarks}
        layout={{ "line-cap": "round" }}
        paint={{ "line-color": color.model, "line-width": width }}
      />
      <Layer
        id={MARKET_DASH_LAYER}
        type="line"
        beforeId={SLOT.lineMarks}
        filter={moving}
        layout={{ "line-cap": "butt" }}
        paint={{
          "line-color": color.card,
          "line-width": ["*", width, 0.36],
          "line-dasharray": FLOW_SEQUENCE[0],
        }}
      />
    </Source>
  );
}

// ─── The layers ─────────────────────────────────────────────────────────────────────────────────

const ROUND = { "line-cap": "round", "line-join": "round" } as const;
const get = (key: string): ExpressionSpecification => ["get", key];
const stateIs = (...states: string[]): ExpressionSpecification =>
  states.length === 1
    ? ["==", get("state"), states[0]!]
    : ["in", get("state"), ["literal", states]];

export function ScenarioLayers({
  scenario,
  clock,
  recentre,
}: {
  scenario: SimulationScenario;
  clock: PlaybackClock;
  recentre: number;
}) {
  const color = useMemo(() => mapPalette(), []);
  const eventAt = startOf(scenario, "event") + EVENT_DELAY_MS;
  const flowsAt = startOf(scenario, "flows");

  const failed = usePlayback(clock, (c) => c.t >= eventAt);
  const inMarket = usePlayback(clock, (c) => marketHourAt(scenario, c.t) !== null);
  const flowsOn = usePlayback(clock, (c) => c.t >= flowsAt);
  const plantsOn = usePlayback(clock, (c) => c.t >= flowsAt + PLANT_ENTER_MS);
  // How far the new state of the lines is from the asset, in km: -1 before the flows chapter, then out
  // to the last line of the story, then every line.
  const reach = usePlayback(clock, (c) => {
    if (c.t < flowsAt) return -1;
    const share = inSteps(easeOut((c.t - flowsAt) / FLOW_TWEEN_MS), WAVE_STEPS);
    return share >= 1 ? 1e9 : Math.round(share * scenario.reachKm * 1.02);
  });

  const reached: ExpressionSpecification = ["<=", get("d"), reach];
  const storyColor: ExpressionSpecification = [
    "case",
    ["all", reached, stateIs("overload")],
    color.critical,
    ["all", reached, stateIs("watch")],
    color.warning,
    // A reduced rating is a fact of the event, not of the new flows.
    ["all", failed, stateIs("derated")],
    color.warning,
    color.grid,
  ];
  // A line that is out is a red dashed line (its own layer) from the moment of the event.
  const inStory: ExpressionSpecification = failed
    ? ["all", ["==", get("story"), true], ["!=", get("state"), "out"]]
    : ["==", get("story"), true];
  // The dashes of a line show its base flow, then its risk flow when the new state reaches it.
  const dashFilter: ExpressionSpecification = [
    "all",
    ...(failed ? [["!=", get("state"), "out"] as ExpressionSpecification] : []),
    [
      "any",
      ["all", ["==", get("case"), "base"], [">", get("d"), reach]],
      ["all", ["==", get("case"), "risk"], ["<=", get("d"), reach]],
    ],
  ];
  const fade = { duration: 500, delay: 0 };

  const lostLink = useMemo(
    () =>
      scenario.lostLink
        ? {
            type: "Feature" as const,
            geometry: { type: "LineString" as const, coordinates: scenario.lostLink },
            properties: {},
          }
        : null,
    [scenario.lostLink],
  );

  // The marks that a label keeps free: the plants, the substations that are cut off, and the asset.
  const marks = useMemo<[number, number][]>(
    () => [
      ...scenario.plants.filter((plant) => plant.placed).map((plant) => plant.point),
      ...scenario.cutOff.map((item) => item.point),
      ...(scenario.asset.kind === "country" || scenario.asset.kind === "area"
        ? []
        : [scenario.asset.point]),
    ],
    [scenario],
  );

  return (
    <>
      <FlowMotion />
      <SimulationCamera scenario={scenario} clock={clock} recentre={recentre} />

      <Source id="sim-grid" type="geojson" data={scenario.geo.grid}>
        {/* The grid model, quiet: the lines that are not in the story */}
        {scenario.fullGrid ? (
          <Layer
            id={SIM_LAYER_IDS.partner}
            type="line"
            beforeId={SLOT.partner}
            filter={["all", ["!=", get("group"), true], ["!=", get("story"), true]]}
            layout={ROUND}
            paint={{ "line-color": color.partner, "line-width": WIDTH.partner }}
          />
        ) : null}
        {scenario.fullGrid ? (
          <Layer
            id={SIM_LAYER_IDS.group}
            type="line"
            beforeId={SLOT.grid}
            filter={["all", ["==", get("group"), true], ["!=", get("story"), true]]}
            layout={ROUND}
            paint={{ "line-color": color.gridMinor, "line-width": WIDTH.group }}
          />
        ) : null}

        {/* The lines of the story */}
        <Layer
          id="sim-story-casing"
          type="line"
          beforeId={SLOT.lineMarks}
          filter={["==", get("story"), true]}
          layout={ROUND}
          paint={{ "line-color": color.card, "line-width": WIDTH.casing }}
        />
        <Layer
          id={SIM_LAYER_IDS.story}
          type="line"
          beforeId={SLOT.lineMarks}
          filter={inStory}
          layout={ROUND}
          paint={{
            "line-color": storyColor,
            "line-color-transition": fade,
            "line-width": WIDTH.story,
          }}
        />
        <Layer
          id={SIM_LAYER_IDS.out}
          type="line"
          beforeId={SLOT.lineMarks}
          filter={stateIs("out")}
          layout={{
            visibility: failed ? "visible" : "none",
            "line-cap": "butt",
            "line-join": "round",
          }}
          paint={{
            "line-color": color.critical,
            "line-width": WIDTH.story,
            "line-dasharray": [1.3, 1.1],
          }}
        />
      </Source>

      {/* The direction of the power flow: white dashes that move along each line of the story */}
      <Source id="sim-flow" type="geojson" data={scenario.geo.flow}>
        <Layer
          id={FLOW_DASH_LAYER}
          type="line"
          beforeId={SLOT.lineMarks}
          filter={dashFilter}
          layout={{
            visibility: inMarket ? "none" : "visible",
            "line-cap": "butt",
            "line-join": "round",
          }}
          paint={{
            "line-color": color.card,
            "line-width": WIDTH.dash,
            "line-dasharray": FLOW_SEQUENCE[0],
          }}
        />
      </Source>

      {/* A lost HVDC link */}
      {lostLink ? (
        <Source id="sim-lost-link" type="geojson" data={lostLink}>
          <Layer
            id="sim-lost-link-casing"
            type="line"
            beforeId={SLOT.lineMarks}
            layout={{ visibility: failed ? "visible" : "none", "line-cap": "round" }}
            paint={{ "line-color": color.card, "line-width": 7 }}
          />
          <Layer
            id="sim-lost-link-line"
            type="line"
            beforeId={SLOT.lineMarks}
            layout={{ visibility: failed ? "visible" : "none", "line-cap": "butt" }}
            paint={{
              "line-color": color.critical,
              "line-width": 4,
              "line-dasharray": [1.3, 1.1],
            }}
          />
        </Source>
      ) : null}

      {/* The market model: one link for each border */}
      {scenario.market ? (
        <MarketLinks links={scenario.market.links} clock={clock} scenario={scenario} />
      ) : null}

      {/* Substations: out of service (red dot), or cut off from the 220-380 kV grid (orange ring) */}
      <Source id="sim-cutoff" type="geojson" data={scenario.geo.cutOff}>
        <Layer
          id="sim-cutoff-halo"
          type="circle"
          beforeId={SLOT.marks}
          layout={{ visibility: failed ? "visible" : "none" }}
          paint={{
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 6, 9, 8.5],
            "circle-color": color.card,
          }}
        />
        <Layer
          id={SIM_LAYER_IDS.cutOff}
          type="circle"
          beforeId={SLOT.marks}
          layout={{ visibility: failed ? "visible" : "none" }}
          paint={{
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 3.2, 9, 5.2],
            "circle-color": ["case", ["==", get("lost"), true], color.critical, color.card],
            "circle-stroke-color": [
              "case",
              ["==", get("lost"), true],
              color.actEdge,
              color.warning,
            ],
            "circle-stroke-width": ["case", ["==", get("lost"), true], MARK.edge, 2.4],
          }}
        />
      </Source>

      {/* Plants: the plant that the event takes away, and the plants that replace lost power */}
      <Source id="sim-plants" type="geojson" data={scenario.geo.plants}>
        <Layer
          id={`${SIM_LAYER_IDS.plants}-lost`}
          type="symbol"
          beforeId={SLOT.marks}
          filter={["==", get("lost"), true]}
          layout={{
            "icon-image": failed ? SIM_PLANT_IMAGE.off : SIM_PLANT_IMAGE.on,
            "icon-size": MARK_ICON_SIZE,
            ...MARK_PLACEMENT,
          }}
        />
        <Layer
          id={SIM_LAYER_IDS.plants}
          type="symbol"
          beforeId={SLOT.marks}
          filter={["!=", get("lost"), true]}
          layout={{
            visibility: plantsOn ? "visible" : "none",
            "icon-image": SIM_PLANT_IMAGE.on,
            "icon-size": MARK_ICON_SIZE,
            ...MARK_PLACEMENT,
          }}
        />
      </Source>

      {/* Labels: the asset first, then the lines, the plants and the zones (label-placement.tsx). */}
      <LabelPlacement marks={marks} />
      {flowsOn && !inMarket
        ? scenario.labelled.map((line, i) => (
            <LineLabel key={line.key} line={line} clock={clock} from={flowsAt} priority={10 + i} />
          ))
        : null}
      {plantsOn && !inMarket
        ? scenario.plants
            .filter((plant) => plant.labelled && !plant.lost)
            .map((plant, i) => (
              <Marker
                key={`${plant.name}:${plant.point[0]}`}
                longitude={plant.point[0]}
                latitude={plant.point[1]}
                anchor="center"
              >
                <PlacedLabel point={plant.point} places={NEXT_TO} gap={9} priority={20 + i}>
                  <div className={`${CHIP} ${ENTER} max-sm:hidden`}>
                    <span className="text-muted-foreground">{plant.name}</span>{" "}
                    <span className="font-semibold tabular-nums">
                      {formatMwChange(plant.deltaMw)}
                    </span>
                  </div>
                </PlacedLabel>
              </Marker>
            ))
        : null}
      {scenario.market?.zones.map((zone, i) => (
        <ZoneLabel
          key={zone.zone}
          zone={zone}
          clock={clock}
          scenario={scenario}
          priority={30 + i}
        />
      ))}
      {/* A country is not a place on the grid: its label gives way to the lines and the plants. */}
      {inMarket ||
      (flowsOn && (scenario.asset.kind === "country" || scenario.asset.kind === "area")) ? null : (
        <AssetLabel scenario={scenario} clock={clock} failed={failed} />
      )}
    </>
  );
}

// ─── The panel of a clicked mark ────────────────────────────────────────────────────────────────

const MODEL_SOURCE = "Engine result · model output, not a measurement";
const num = (value: unknown) => Number(value ?? 0);

const STATE_TEXT: Record<string, string> = {
  out: "Out of service in the risk case",
  overload: "Above its rating in the risk case (new)",
  watch: "Above 70 % of its rating in the risk case (new)",
  derated: "Rating reduced by the scenario",
  none: "In its limits",
};

/** The panel of a clicked mark of the simulation, from its layer and its properties. */
export function inspectSimulation(
  layerId: string,
  p: Record<string, unknown>,
): InspectedAsset | null {
  const ids = SIM_LAYER_IDS;
  if (
    layerId === ids.story ||
    layerId === ids.out ||
    layerId === ids.group ||
    layerId === ids.partner
  ) {
    const state = String(p.state ?? "none");
    return {
      kind: `Line · ${num(p.kv)} kV · model`,
      name: String(p.name ?? "Line"),
      level:
        state === "overload" || state === "out"
          ? "critical"
          : state === "none"
            ? undefined
            : "warning",
      facts: [
        { label: "State", value: STATE_TEXT[state] ?? state },
        {
          label: "Flow",
          value: `${formatMw(Math.abs(num(p.base_mw)))} → ${state === "out" ? "0 MW" : formatMw(Math.abs(num(p.risk_mw)))}`,
        },
        {
          label: "Loading",
          value: `${formatPct(num(p.base_pct))} → ${state === "out" ? "0 %" : formatPct(num(p.risk_pct))}`,
        },
      ],
      source: `${MODEL_SOURCE}. Baseline → risk case. Loading is the flow in % of the typical rating of the voltage level.`,
    };
  }
  if (layerId === ids.cutOff) {
    const lost = p.lost === true;
    return {
      kind: lost ? "Substation · out of service" : "Substation · cut off",
      name: String(p.name ?? "Substation"),
      level: lost ? "critical" : "warning",
      facts: [
        { label: "Load cut off", value: formatMw(num(p.cut_mw)) },
        { label: "Fed again at 150 or 70 kV", value: formatMw(num(p.backfed_mw)) },
        { label: "Not served", value: formatMw(num(p.unserved_mw)) },
      ],
      source: `${MODEL_SOURCE}. The 150 kV and 70 kV grids are not in the model: the backfeed is a rule (backfeed-v1).`,
    };
  }
  if (layerId === ids.plants || layerId === `${ids.plants}-lost`) {
    return {
      kind: `Plant · ${String(p.fuel ?? "Other")}`,
      name: String(p.name ?? "Plant"),
      level: p.lost === true ? "critical" : undefined,
      facts: [
        { label: "Capacity (upper limit)", value: formatMw(num(p.mw)) },
        ...(typeof p.nominal_mw === "number" && p.nominal_mw !== num(p.mw)
          ? [{ label: "Nominal power", value: formatMw(p.nominal_mw) }]
          : []),
        { label: "Output", value: `${formatMw(num(p.base_mw))} → ${formatMw(num(p.risk_mw))}` },
        { label: "Change", value: formatMwChange(num(p.delta_mw)) },
      ],
      source: `${MODEL_SOURCE}. Baseline → risk case (merit-order dispatch of the model).`,
    };
  }
  return null;
}
