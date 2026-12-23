// The central query-key factory. Every TanStack Query key of the
// app comes from here, so that one place knows what to invalidate.
import type { ArticlePage } from "./articles";
import type { EventFilters } from "./events";

export const queryKeys = {
  alerts: {
    all: ["alerts"] as const,
    /** The newest Emergency alerts (alert-v1 severity 3), for the toast of the live map. */
    emergency: () => [...queryKeys.alerts.all, "emergency"] as const,
  },
  articles: {
    all: ["articles"] as const,
    /** One page of the fetched items (the table of /monitoring/signals), with its filters. */
    page: ({ page, pageSize, result, rule, language, sourceId, tier }: ArticlePage) =>
      [
        ...queryKeys.articles.all,
        "page",
        {
          page,
          pageSize,
          result: result ?? null,
          rule: rule ?? null,
          language: language ?? null,
          sourceId: sourceId ?? null,
          tier: tier ?? null,
        },
      ] as const,
  },
  events: {
    all: ["events"] as const,
    lists: () => [...queryKeys.events.all, "list"] as const,
    list: (filters: EventFilters) =>
      [
        ...queryKeys.events.lists(),
        {
          category: filters.category ?? null,
          kind: filters.kind ?? null,
          country: filters.country ?? null,
          minConfidence: filters.minConfidence ?? null,
          view: filters.view ?? "important",
        },
      ] as const,
    /** The active events with a point, for the pins of the map. */
    map: () => [...queryKeys.events.all, "map"] as const,
  },
  notificationLog: {
    all: ["notification-log"] as const,
    /** One page of the log of the alert bot (the page /administration/logs), newest first. */
    page: (page: number) => [...queryKeys.notificationLog.all, "page", page] as const,
  },
  outages: {
    all: ["outages"] as const,
    /** The outages of the map that cover the time now (outage-layer-v2). */
    map: () => [...queryKeys.outages.all, "map"] as const,
  },
  weather: {
    all: ["weather"] as const,
    /** The extreme-weather forecast items of the map (wx-forecast-v1). */
    map: () => [...queryKeys.weather.all, "map"] as const,
  },
  person: {
    all: ["person"] as const,
    /** The signed-in person, for the sidebar. */
    current: () => [...queryKeys.person.all, "current"] as const,
  },
  scenarioChats: {
    all: ["scenario-chats"] as const,
    /** All stored chats of the Scenario Builder (the full history). */
    list: () => [...queryKeys.scenarioChats.all, "list"] as const,
  },
  scenarios: {
    all: ["scenarios"] as const,
    /** The list of the stored scenario runs. */
    runs: () => [...queryKeys.scenarios.all, "runs"] as const,
    /** One stored run with its result. A stored run does not change. */
    run: (runId: string) => [...queryKeys.scenarios.all, "run", runId] as const,
    /** The PyPSA zonal market model of one run. It changes until its status is final. */
    zonal: (runId: string) => [...queryKeys.scenarios.all, "zonal", runId] as const,
    /** The scenario picker of the live map. It is under `runs`, so a new run refreshes it too. */
    mapList: () => [...queryKeys.scenarios.runs(), "map"] as const,
    /** One run for the live map. */
    map: (runId: string) => [...queryKeys.scenarios.all, "map", runId] as const,
    /** The flow of every line of one run, for the live map (flow-field-v2). */
    mapFlows: (runId: string) => [...queryKeys.scenarios.all, "map-flows", runId] as const,
    /** The lines of the engine's grid model, for a simulation on the live map. Reference data. */
    modelGrid: () => [...queryKeys.scenarios.all, "model-grid"] as const,
    /** The stored PDF report of one run (scenario-report-v1), or null. */
    report: (runId: string) => [...queryKeys.scenarios.all, "report", runId] as const,
  },
  settings: {
    all: ["settings"] as const,
    /** The on/off switch of each alert-bot channel (the block "Notifications" of the Settings page). */
    notifications: () => [...queryKeys.settings.all, "notifications"] as const,
  },
  status: {
    all: ["status"] as const,
    /** The state of the top bar: events to act on now, the age of the data, the pipeline switch. */
    current: () => [...queryKeys.status.all, "current"] as const,
  },
} as const;
