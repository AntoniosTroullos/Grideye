"use client";

import "./map.css";

import { useQuery } from "@tanstack/react-query";
import { Play, X } from "lucide-react";
import dynamic from "next/dynamic";
import { type CSSProperties, useCallback, useState } from "react";
import { MapProvider } from "react-map-gl/maplibre";
import { ChatWidget } from "@/components/chat/chat-widget";
import { Button } from "@/components/ui/button";
import { useSidebar } from "@/components/ui/sidebar";
import { eventQueries } from "@/lib/queries/events";
import { outageQueries } from "@/lib/queries/outages";
import { weatherQueries } from "@/lib/queries/weather";
import {
  AssetInspectorCard,
  type BelgiumGridData,
  type CameraTarget,
  type InspectedAsset,
} from "./belgium-grid-layers";
import { useEmergencyToasts } from "./emergency-toasts";
import { MapLegend } from "./map-legend";
import { ScenarioPanel, ScenarioPanelState } from "./scenario-panel";
import { ScenarioPicker } from "./scenario-picker";
import { ScenarioTimeline } from "./scenario-timeline";
import { useSimulation } from "./simulation-context";
import { shownWeather, weatherHazards } from "./weather-layers";

function MapLoading() {
  return (
    <div className="absolute inset-0 grid animate-in place-items-center pl-(--map-cover) text-sm text-muted-foreground delay-300 duration-200 fill-mode-backwards fade-in">
      Loading the map…
    </div>
  );
}

/** The views of the map: the camera moves to the area. */
const VIEWS: { kind: CameraTarget["kind"]; label: string; title: string }[] = [
  { kind: "belgium", label: "Belgium", title: "Show Belgium (Elia)" },
  {
    kind: "elia_group",
    label: "Elia Group",
    title: "Show Belgium and the 50Hertz area in Germany",
  },
  { kind: "central_europe", label: "Central Europe", title: "Show the grid of Central Europe" },
  { kind: "europe", label: "Europe", title: "Show the grid of all of Europe" },
];

const MapView = dynamic(() => import("./map-view"), { ssr: false, loading: MapLoading });

/**
 * The live map with its controls: the scenario bar, the legend with the layers, the item panel. While a
 * simulation plays (map-scenario-v4), the legend and the chat give their place to the panel of the
 * simulation at the right and to its timeline at the bottom.
 */
export function MapShell() {
  const { state: sidebarState, isMobile } = useSidebar();
  const cover = isMobile
    ? "0px"
    : sidebarState === "expanded"
      ? "var(--sidebar-width)"
      : "var(--sidebar-width-icon)";

  const {
    scenarios,
    scenariosStatus,
    scenarioId,
    scenario,
    scenarioStatus,
    scenarioError,
    selectScenario,
    active,
    ready,
    clock,
    start,
    exit,
    recentre,
    showChapterView,
    cameraTarget,
    fly,
    toggles,
    setToggles,
  } = useSimulation();

  const gridQuery = useQuery<BelgiumGridData>({
    queryKey: ["belgium-elia-grid"],
    queryFn: async () => {
      const res = await fetch("/api/grid/belgium");
      if (!res.ok) throw new Error(`Grid API ${res.status}`);
      return (await res.json()) as BelgiumGridData;
    },
    staleTime: 300_000,
  });

  // The active events with a point (europe-grid-layers.tsx).
  const eventsQuery = useQuery(eventQueries.map());
  const mapEvents = eventsQuery.data?.items ?? [];

  // The ENTSO-E outages of the time now (outage-layers.tsx): rings on plants, dashed lines.
  const outagesQuery = useQuery(outageQueries.map());

  // The extreme-weather forecast (weather-layers.tsx): the items at Prepare or higher are drawn.
  const weatherQuery = useQuery(weatherQueries.map());
  const weatherItems = weatherQuery.data?.items ?? [];

  const [inspectedAsset, setInspectedAsset] = useState<InspectedAsset | null>(null);
  const [chatOpen, setChatOpen] = useState(false);

  // A new Emergency slides in as a toast (emergency-toasts.tsx). "Show on map" ends a simulation, turns
  // the events layer on, and asks the map view to go to the event and open its panel.
  const [focusEventId, setFocusEventId] = useState<string | null>(null);
  const clearFocus = useCallback(() => setFocusEventId(null), []);
  const showEvent = useCallback(
    (eventId: string) => {
      if (active) exit();
      setToggles((t) => (t.events ? t : { ...t, events: true }));
      setFocusEventId(eventId);
    },
    [active, exit, setToggles],
  );
  useEmergencyToasts(showEvent);

  // Next.js hides this page with React <Activity> when a person opens another page (`cacheComponents`,
  // guide "Preserving UI state"). react-map-gl then destroys its MapLibre map. On show it makes a new
  // map, but the effects of its sources, layers and markers run first, on the destroyed map, so the map
  // came back without its grid layers. So the map view is in the page only while the page is visible:
  // each show mounts a complete new map, with the view that the person left (map-memory.ts). The
  // panel of an asset closes, as it does when Next.js removes the page after 3 other pages. React
  // calls this ref on show and its cleanup on hide. They only set a state, so the extra calls of
  // Strict Mode do not mount the map two times.
  const [visible, setVisible] = useState(false);
  const trackVisibility = useCallback((node: HTMLDivElement | null) => {
    if (!node) return;
    setVisible(true);
    return () => {
      setVisible(false);
      setInspectedAsset(null);
    };
  }, []);

  return (
    <MapProvider>
      <div
        ref={trackVisibility}
        data-chat={chatOpen && !active ? "open" : "closed"}
        data-sim={active ? "on" : "off"}
        style={{ "--map-cover": cover } as CSSProperties}
        className="fixed inset-x-0 top-12 bottom-0 z-0 overflow-hidden bg-muted"
      >
        {visible ? (
          <MapView
            cover={cover}
            grid={gridQuery.data}
            toggles={toggles}
            simulating={active}
            scenario={ready ? scenario : null}
            clock={clock}
            recentre={recentre}
            cameraTarget={cameraTarget}
            onInspectAsset={setInspectedAsset}
            selectedEventId={inspectedAsset?.eventId ?? null}
            focusEventId={focusEventId}
            onFocusDone={clearFocus}
            events={mapEvents}
            weather={weatherItems}
            outages={outagesQuery.data}
          />
        ) : (
          <MapLoading />
        )}

        {/* Top left: the scenario of the map, and the views */}
        <div
          style={{ left: `calc(${cover} + 0.75rem)` }}
          className="absolute top-3 z-10 flex max-w-[calc(100%-var(--map-cover)-var(--sim-panel-w)-2.25rem)] flex-wrap items-center gap-1.5 rounded-lg border border-border-strong bg-card px-2 py-1.5 shadow-sm max-md:left-3 max-md:max-w-[calc(100%-1.5rem)]"
        >
          {/* Scenario picker: the stored engine runs */}
          <ScenarioPicker
            scenarios={scenarios}
            status={scenariosStatus}
            value={scenarioId}
            current={
              scenario
                ? { id: scenario.id, title: scenario.title, typeLabel: scenario.typeLabel }
                : null
            }
            onSelect={(runId) => selectScenario(runId)}
          />

          {active ? (
            <Button
              size="sm"
              variant="outline"
              onClick={exit}
              className="h-7 gap-1.5 px-2.5 text-xs"
              title="End the simulation and show the live map"
            >
              <X className="size-3.5" />
              End simulation
            </Button>
          ) : (
            <Button
              size="sm"
              disabled={!scenario}
              onClick={() => {
                setInspectedAsset(null);
                start();
              }}
              className="h-7 gap-1.5 px-2.5 text-xs"
              title="Play this scenario on the map"
            >
              <Play className="size-3.5" />
              Simulate
            </Button>
          )}

          <span className="h-4 w-px bg-border max-lg:hidden" />

          {/* The views: one joined control, text only */}
          <div
            role="group"
            aria-label="Map view"
            className="flex items-center overflow-hidden rounded-md border border-border-strong max-lg:hidden"
          >
            {VIEWS.map((view) => (
              <button
                key={view.kind}
                type="button"
                title={view.title}
                onClick={() => fly({ kind: view.kind })}
                className="h-7 cursor-pointer border-l border-border px-2.5 text-xs font-medium text-foreground-soft first:border-l-0 hover:bg-muted hover:text-foreground active:bg-secondary-hover"
              >
                {view.label}
              </button>
            ))}
          </div>
        </div>

        {/* Simulation: the panel at the right and the timeline at the bottom */}
        {active ? (
          ready && scenario ? (
            <>
              <ScenarioPanel key={scenario.id} scenario={scenario} clock={clock} onExit={exit} />
              <div className="pointer-events-none absolute right-[calc(var(--sim-panel-w)+1.5rem)] bottom-3 left-[calc(var(--map-cover)+0.75rem)] z-20 transition-[left] duration-200 ease-drawer max-md:right-3 max-md:left-3">
                <ScenarioTimeline
                  key={scenario.id}
                  scenario={scenario}
                  clock={clock}
                  onShowView={showChapterView}
                />
              </div>
            </>
          ) : (
            <ScenarioPanelState
              title={scenario?.title ?? null}
              state={scenarioStatus === "error" ? "error" : "loading"}
              error={scenarioError}
              onExit={exit}
            />
          )
        ) : null}

        {/* Bottom left: the legend with the layers, and next to it the panel of a clicked item */}
        <div
          className={`pointer-events-none absolute left-[calc(var(--map-cover)+0.75rem)] z-20 flex max-w-[calc(100%-var(--map-cover)-1.5rem)] items-end gap-2 transition-[left] duration-200 ease-drawer max-md:left-3 max-md:max-w-[calc(100%-1.5rem)] ${
            active ? "bottom-[calc(var(--sim-timeline-h)+1.5rem)]" : "bottom-3"
          }`}
        >
          {!active ? (
            <MapLegend
              toggles={toggles}
              onToggle={(key) => setToggles((t) => ({ ...t, [key]: !t[key] }))}
              events={eventsQuery.isError ? "offline" : eventsQuery.data ? mapEvents.length : null}
              weather={
                weatherQuery.isError
                  ? "offline"
                  : weatherQuery.data
                    ? shownWeather(weatherItems).length
                    : null
              }
              weatherHazards={weatherHazards(weatherItems)}
              outages={{ data: outagesQuery.data, offline: outagesQuery.isError }}
            />
          ) : null}
          <AssetInspectorCard asset={inspectedAsset} onClose={() => setInspectedAsset(null)} />
        </div>
        {active ? null : <ChatWidget open={chatOpen} onOpenChange={setChatOpen} />}
      </div>
    </MapProvider>
  );
}
