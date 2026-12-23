"use client";

// The simulation that the live map plays. The list, the chosen run,
// its flow field, the grid model and its market model come from the database and the engine through
// TanStack Query. The playback clock, the chosen run and the layer switches are page state, kept here so
// that they stay when a person goes to another page and back.
import type { MapScenarioItem } from "@grideye/shared";
import { useQuery } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { mapScenarioQueries } from "@/lib/queries/map-scenarios";
import { scenarioQueries } from "@/lib/queries/scenarios";
import type { CameraTarget, LayerToggles } from "./belgium-grid-layers";
import { PlaybackClock } from "./playback";
import { type ChapterId, type SimulationScenario, toSimulationScenario } from "./scenario-model";

type LoadState = "pending" | "error" | "success";

type SimulationContextValue = {
  /** The scenario picker: the newest engine runs that the map can draw. */
  scenarios: MapScenarioItem[];
  scenariosStatus: LoadState;
  scenariosError: Error | null;
  /** The run id of the chosen scenario. Null: the list is empty. */
  scenarioId: string | null;
  /** The chosen scenario. Null while it loads, or when there is none. */
  scenario: SimulationScenario | null;
  scenarioStatus: LoadState;
  scenarioError: Error | null;
  selectScenario: (runId: string, autoStart?: boolean) => void;
  /** True: a simulation is on the map (also while its data loads). */
  active: boolean;
  /** True: the simulation has all its data, and the playback can run. */
  ready: boolean;
  /** The clock of the playback. One object for the life of the page. */
  clock: PlaybackClock;
  /** Starts the simulation of the chosen run, or of `runId`, from its first chapter. */
  start: (runId?: string) => void;
  /** Ends the simulation: the map shows the live layers again. */
  exit: () => void;
  /** Moves the playhead to the start of a chapter. */
  jumpTo: (id: ChapterId) => void;
  /** Counts up when a person asks for the view of the chapter again. */
  recentre: number;
  showChapterView: () => void;
  cameraTarget: CameraTarget | null;
  fly: (target: Omit<CameraTarget, "seq">) => void;
  toggles: LayerToggles;
  setToggles: (v: LayerToggles | ((prev: LayerToggles) => LayerToggles)) => void;
};

const SimulationContext = createContext<SimulationContextValue | null>(null);

export function SimulationProvider({ children }: { children: ReactNode }) {
  const list = useQuery(mapScenarioQueries.list());
  const scenarios = useMemo(() => list.data?.items ?? [], [list.data]);

  // The newest run of the list is the default scenario (the list has only runs that the map can draw).
  const [chosenId, setChosenId] = useState<string | null>(null);
  const scenarioId = chosenId ?? scenarios[0]?.runId ?? null;
  const [active, setActive] = useState(false);
  // Counts the starts: a second start of the same run plays it again from the first chapter.
  const [startCount, setStartCount] = useState(0);
  const [recentre, setRecentre] = useState(0);

  const detail = useQuery({
    ...mapScenarioQueries.detail(scenarioId ?? ""),
    enabled: scenarioId !== null,
  });
  // The data that only a simulation needs. The first request for the flow field of a run makes the
  // engine calculate it (about a second).
  const playing = active && scenarioId !== null;
  const flows = useQuery({ ...mapScenarioQueries.flows(scenarioId ?? ""), enabled: playing });
  const grid = useQuery({ ...mapScenarioQueries.modelGrid(), enabled: active });
  const zonal = useQuery({ ...scenarioQueries.zonal(scenarioId ?? ""), enabled: playing });

  const scenario = useMemo(
    () =>
      detail.data ? toSimulationScenario(detail.data, flows.data, grid.data, zonal.data) : null,
    [detail.data, flows.data, grid.data, zonal.data],
  );

  // A query that failed does not stop the simulation: the map then shows less (scenario-model.ts).
  const settled = (query: { isSuccess: boolean; isError: boolean }) =>
    query.isSuccess || query.isError;
  // The market model of a new run can still solve (about 10 s). The simulation does not wait for it:
  // its chapter comes to the timeline when the model is ready.
  const ready = playing && scenario !== null && settled(flows) && settled(grid) && settled(zonal);

  // The layers of the legend (map-legend.tsx). All are on at the start, but not the plants (user
  // request, 2026-12-10).
  const [toggles, setToggles] = useState<LayerToggles>({
    partnerGrid: true,
    lowerVoltage: true,
    plants: false,
    substations: true,
    planned: true,
    events: true,
    weather: true,
    outages: true,
  });

  const [clock] = useState(() => new PlaybackClock());
  const [cameraTarget, setCameraTarget] = useState<CameraTarget | null>(null);
  const fly = useCallback((target: Omit<CameraTarget, "seq">) => {
    setCameraTarget((prev) => ({ ...target, seq: (prev?.seq ?? 0) + 1 }));
  }, []);

  // The playback starts when the data of the simulation is complete, one time for each start.
  const duration = scenario?.duration ?? 0;
  const played = useRef<string | null>(null);
  useEffect(() => {
    if (!active) {
      played.current = null;
      clock.reset();
      return;
    }
    if (!ready) return;
    clock.setDuration(duration);
    const key = `${scenarioId}:${startCount}`;
    if (played.current === key) return;
    played.current = key;
    clock.reset();
    clock.play();
  }, [active, ready, duration, scenarioId, startCount, clock]);

  const start = useCallback(
    (runId?: string) => {
      if (runId) setChosenId(runId);
      clock.reset();
      setActive(true);
      setStartCount((count) => count + 1);
    },
    [clock],
  );

  const selectScenario = useCallback(
    (runId: string, autoStart = false) => {
      setChosenId(runId);
      if (autoStart || active) {
        clock.reset();
        setActive(true);
        setStartCount((count) => count + 1);
      }
    },
    [active, clock],
  );

  const exit = useCallback(() => {
    setActive(false);
    clock.reset();
    fly({ kind: "belgium" });
  }, [clock, fly]);

  const chapters = scenario?.chapters;
  const jumpTo = useCallback(
    (id: ChapterId) => {
      const chapter = chapters?.find((item) => item.id === id);
      if (chapter) clock.seek(chapter.start);
    },
    [chapters, clock],
  );

  const showChapterView = useCallback(() => setRecentre((count) => count + 1), []);

  const value = useMemo<SimulationContextValue>(
    () => ({
      scenarios,
      scenariosStatus: list.status,
      scenariosError: list.error,
      scenarioId,
      scenario,
      scenarioStatus: scenarioId === null && list.status === "success" ? "success" : detail.status,
      scenarioError: detail.error,
      selectScenario,
      active,
      ready,
      clock,
      start,
      exit,
      jumpTo,
      recentre,
      showChapterView,
      cameraTarget,
      fly,
      toggles,
      setToggles,
    }),
    [
      scenarios,
      list.status,
      list.error,
      scenarioId,
      scenario,
      detail.status,
      detail.error,
      selectScenario,
      active,
      ready,
      clock,
      start,
      exit,
      jumpTo,
      recentre,
      showChapterView,
      cameraTarget,
      fly,
      toggles,
    ],
  );

  return <SimulationContext.Provider value={value}>{children}</SimulationContext.Provider>;
}

export function useSimulation(): SimulationContextValue {
  const ctx = useContext(SimulationContext);
  if (!ctx) throw new Error("useSimulation must be used inside SimulationProvider");
  return ctx;
}
