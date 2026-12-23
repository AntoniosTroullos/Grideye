// Map scenarios, browser side: the picker list and one stored engine run. Both are
// TanStack queries with the keys of `keys.ts`. No data fetch in `useEffect`.
import {
  type MapFlowFieldAnswer,
  type MapScenarioDetail,
  type MapScenarioList,
  type ModelGrid,
  mapFlowFieldAnswerSchema,
  mapScenarioDetailSchema,
  mapScenarioListSchema,
  modelGridSchema,
} from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";
import { ScenarioApiError } from "./scenarios";

const errorBodySchema = z.object({ error: z.string() });

async function get(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal });
  if (!response.ok) {
    const body = errorBodySchema.safeParse(await response.json().catch(() => null));
    throw new ScenarioApiError(
      body.success ? body.data.error : `The map scenarios answered HTTP ${response.status}.`,
      response.status,
    );
  }
  return response.json();
}

export const mapScenarioQueries = {
  /** The newest engine runs that the map can draw. */
  list: () =>
    queryOptions({
      queryKey: queryKeys.scenarios.mapList(),
      queryFn: async ({ signal }): Promise<MapScenarioList> =>
        mapScenarioListSchema.parse(await get("/api/map/scenarios", signal)),
      staleTime: 30_000,
    }),
  /** One stored run. A stored run does not change. */
  detail: (runId: string) =>
    queryOptions({
      queryKey: queryKeys.scenarios.map(runId),
      queryFn: async ({ signal }): Promise<MapScenarioDetail> =>
        mapScenarioDetailSchema.parse(await get(`/api/map/scenarios/${runId}`, signal)),
      staleTime: Number.POSITIVE_INFINITY,
    }),
  /**
   * The flow of every line of the grid model for one run (flow-field-v2). The first request makes the
   * engine calculate it. An answer with a field does not change; an answer without one is asked again
   * later, because the engine can be back.
   */
  flows: (runId: string) =>
    queryOptions({
      queryKey: queryKeys.scenarios.mapFlows(runId),
      queryFn: async ({ signal }): Promise<MapFlowFieldAnswer> =>
        mapFlowFieldAnswerSchema.parse(await get(`/api/map/scenarios/${runId}/flows`, signal)),
      staleTime: (query) => (query.state.data?.field ? Number.POSITIVE_INFINITY : 60_000),
    }),
  /** The lines of the engine's grid model. Reference data that changes only with a new build. */
  modelGrid: () =>
    queryOptions({
      queryKey: queryKeys.scenarios.modelGrid(),
      queryFn: async ({ signal }): Promise<ModelGrid> =>
        modelGridSchema.parse(await get("/api/grid/model", signal)),
      staleTime: Number.POSITIVE_INFINITY,
    }),
};
