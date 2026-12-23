// Calls and query options of the scenario builder. A draft, a follow-up and a run
// are mutations (POST). The stored runs are queries. No data fetch in `useEffect`.
// The engine payloads have the types of @grideye/engine-client (generated from the engine's OpenAPI
// file). Zod checks the part of each answer that GRIDEYE adds, and that the payload is model output.
// This module has no server-only and no client-only import.
import type {
  Proposal,
  ScenarioDraftResponse,
  ScenarioRunResponse,
  ScenarioSpec,
  ZonalResponse,
} from "@grideye/engine-client";
import {
  type ScenarioDraftBody,
  type ScenarioInputs,
  type ScenarioRunListResponse,
  scenarioDraftAnswerSchema,
  scenarioFollowupAnswerSchema,
  scenarioRunAnswerSchema,
  scenarioRunListResponseSchema,
} from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";

/** Answer of POST /api/scenarios/draft. */
export interface ScenarioDraftAnswer {
  inputs: ScenarioInputs;
  draft: ScenarioDraftResponse;
  /** Who wrote the drafts: the engine rules (`scenario-drafter-v1`). */
  drafter: { by: "rules"; note: string | null };
}

/** One calculated scenario: answer of POST /api/scenarios/run and of GET /api/scenarios/runs/<id>. */
export interface ScenarioRunAnswer {
  runId: string;
  finishedAt: string;
  inputs: ScenarioInputs;
  result: ScenarioRunResponse;
}

/** The API did not answer HTTP 2xx. The message is the text of the API, written for the person. */
export class ScenarioApiError extends Error {
  override readonly name = "ScenarioApiError";
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const errorBodySchema = z.object({ error: z.string() });

async function failure(response: Response): Promise<ScenarioApiError> {
  const body = errorBodySchema.safeParse(await response.json().catch(() => null));
  return new ScenarioApiError(
    body.success ? body.data.error : `The scenario builder answered HTTP ${response.status}.`,
    response.status,
  );
}

async function post(path: string, body: unknown): Promise<unknown> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await failure(response);
  return response.json();
}

async function get(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal });
  if (!response.ok) throw await failure(response);
  return response.json();
}

export const scenarioApi = {
  async draft(body: ScenarioDraftBody): Promise<ScenarioDraftAnswer> {
    const json = await post("/api/scenarios/draft", body);
    scenarioDraftAnswerSchema.parse(json);
    return json as ScenarioDraftAnswer;
  },
  async followUp(body: { spec: ScenarioSpec; message: string }): Promise<Proposal> {
    const json = await post("/api/scenarios/followup", body);
    scenarioFollowupAnswerSchema.parse(json);
    return (json as { proposal: Proposal }).proposal;
  },
  async run(spec: ScenarioSpec): Promise<ScenarioRunAnswer> {
    const json = await post("/api/scenarios/run", { spec });
    scenarioRunAnswerSchema.parse(json);
    return json as ScenarioRunAnswer;
  },
  /**
   * Solves the PyPSA zonal market model of a stored run (again): for a run made before the model
   * (engine-0.4.0), and after a failed or stopped solve. The answer comes when the solve is done.
   */
  async solveZonal(runId: string): Promise<ZonalRunAnswer> {
    return (await post(`/api/scenarios/runs/${runId}/zonal`, {})) as ZonalRunAnswer;
  },
};

export const scenarioQueries = {
  /** The newest stored runs. */
  runs: () =>
    queryOptions({
      queryKey: queryKeys.scenarios.runs(),
      queryFn: async ({ signal }): Promise<ScenarioRunListResponse> =>
        scenarioRunListResponseSchema.parse(await get("/api/scenarios/runs", signal)),
      staleTime: 30_000,
    }),
  /** One stored run. It does not change, so the browser asks one time. */
  run: (runId: string) =>
    queryOptions({
      queryKey: queryKeys.scenarios.run(runId),
      queryFn: async ({ signal }): Promise<ScenarioRunAnswer> => {
        const json = await get(`/api/scenarios/runs/${runId}`, signal);
        scenarioRunAnswerSchema.parse(json);
        return json as ScenarioRunAnswer;
      },
      staleTime: Number.POSITIVE_INFINITY,
    }),
  /**
   * The PyPSA zonal market model of one run: polled every 3 s while it runs. "none" is final: no
   * solve was started for the run, and only `scenarioApi.solveZonal` starts one.
   */
  zonal: (runId: string) =>
    queryOptions({
      queryKey: queryKeys.scenarios.zonal(runId),
      queryFn: async ({ signal }): Promise<ZonalRunAnswer> =>
        (await get(`/api/scenarios/runs/${runId}/zonal`, signal)) as ZonalRunAnswer,
      refetchInterval: (query) => (query.state.data?.status === "running" ? 3_000 : false),
    }),
};

/** GET /api/scenarios/runs/<id>/zonal (lib/server/scenarios.ts, runZonalForRun). */
export interface ZonalRunAnswer {
  status: "succeeded" | "running" | "failed" | "none";
  zonalRunId: string | null;
  error: string | null;
  result: ZonalResponse | null;
}
