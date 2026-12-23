// Scenarios of the signed-in person: drafts, runs, line flows and the market model (/v1/ui/scenarios/...).
// The API runs the engine, checks each scenario and stores each run. Every number is model output. The
// only thing that this module adds is the weather forecast for the hours of a run (`weather.ts`).
import "server-only";
import type {
  Proposal,
  ScenarioDraftResponse,
  ScenarioRunResponse,
  ZonalResponse,
} from "@grideye/engine-client";
import {
  type MapFlowFieldAnswer,
  mapFlowFieldAnswerSchema,
  type ScenarioDraftBody,
  type ScenarioFollowupBody,
  type ScenarioInputs,
  type ScenarioRunBody,
  type ScenarioRunListQuery,
  type ScenarioRunListResponse,
  scenarioDraftAnswerSchema,
  scenarioFollowupAnswerSchema,
  scenarioRunAnswerSchema,
  scenarioRunListResponseSchema,
} from "@grideye/shared";
import { z } from "zod";
import { ApiError, type CallOptions, EventNotFoundError, findUi, queryOf, readUi } from "./api";
import { zoneForecast } from "./weather";

export { EngineUnavailableError, EventNotFoundError, ScenarioRejectedError } from "./api";

const RUN_TIMEOUT_MS = 60_000;
/** The forecast covers at most a week: the engine uses its typical profiles for the hours after it. */
const FORECAST_MAX_HOURS = 168;
const DEFAULT_HOURS = 24;

export interface ScenarioDraftAnswer {
  inputs: ScenarioInputs;
  draft: ScenarioDraftResponse;
  drafter: { by: "rules"; note: string | null };
}

export interface ScenarioRunAnswer {
  runId: string;
  finishedAt: string;
  inputs: ScenarioInputs;
  result: ScenarioRunResponse;
}

/** Drafts for a request in words, for an event, or for the two together. */
export async function draftScenarios(
  body: ScenarioDraftBody,
  options?: CallOptions,
): Promise<ScenarioDraftAnswer> {
  try {
    const answer = await readUi("scenarios/draft", scenarioDraftAnswerSchema, {
      ...options,
      method: "POST",
      body,
    });
    return answer as unknown as ScenarioDraftAnswer;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) throw new EventNotFoundError();
    throw error;
  }
}

/** One scenario with the change that the person asks for in words. */
export async function followUpScenario(
  body: ScenarioFollowupBody,
  options?: CallOptions,
): Promise<{ proposal: Proposal }> {
  const answer = await readUi("scenarios/followup", scenarioFollowupAnswerSchema, {
    ...options,
    method: "POST",
    body,
  });
  return answer as unknown as { proposal: Proposal };
}

/** The spec as the engine reads it, with its input rows. `ScenarioRejectedError` when it is not valid. */
export async function checkScenarioSpec(
  spec: Record<string, unknown>,
  options?: CallOptions,
): Promise<Proposal> {
  const answer = await readUi("scenarios/check", scenarioFollowupAnswerSchema, {
    ...options,
    method: "POST",
    body: { spec },
  });
  return answer.proposal as unknown as Proposal;
}

function forecastHours(spec: Record<string, unknown>): number {
  const hours = typeof spec.duration_hours === "number" ? spec.duration_hours : 0;
  return Math.min(FORECAST_MAX_HOURS, Math.max(1, Math.ceil(hours || DEFAULT_HOURS)));
}

/** Calculates a scenario in the engine. The API stores the run. */
export async function runScenario(
  body: ScenarioRunBody,
  options?: CallOptions,
): Promise<ScenarioRunAnswer> {
  const weather = await zoneForecast(forecastHours(body.spec));
  const answer = await readUi("scenarios/run", scenarioRunAnswerSchema, {
    timeoutMs: RUN_TIMEOUT_MS,
    ...options,
    method: "POST",
    body: { spec: body.spec, weather },
  });
  return answer as unknown as ScenarioRunAnswer;
}

/** One stored run. Null: no such run of this person. */
export async function getScenarioRun(
  runId: string,
  options?: CallOptions,
): Promise<ScenarioRunAnswer | null> {
  const answer = await findUi(`scenarios/runs/${runId}`, scenarioRunAnswerSchema, options);
  return answer as unknown as ScenarioRunAnswer | null;
}

export function listScenarioRuns(
  query: ScenarioRunListQuery = { q: "", limit: 12 },
): Promise<ScenarioRunListResponse> {
  return readUi(`scenarios/runs${queryOf(query)}`, scenarioRunListResponseSchema);
}

/** The flow of every line of the grid model for a run (`flow-field-v2`). Null: no such run. */
export function getFlowFieldForRun(runId: string): Promise<MapFlowFieldAnswer | null> {
  return findUi(`scenarios/runs/${runId}/flows`, mapFlowFieldAnswerSchema, {
    timeoutMs: RUN_TIMEOUT_MS,
  });
}

// ─── The market model of a run (zonal-pypsa-v1) ─────────────────────────────────────────────────

const zonalAnswerSchema = z.object({
  status: z.enum(["succeeded", "running", "failed", "none"]),
  zonalRunId: z.string().nullable(),
  error: z.string().nullable(),
  result: z.looseObject({}).nullable(),
});

export interface ZonalRunAnswer {
  status: "succeeded" | "running" | "failed" | "none";
  zonalRunId: string | null;
  error: string | null;
  result: ZonalResponse | null;
}

const NO_ZONAL: ZonalRunAnswer = { status: "none", zonalRunId: null, error: null, result: null };

export async function getZonalForRun(runId: string): Promise<ZonalRunAnswer> {
  const answer = await findUi(`scenarios/runs/${runId}/zonal`, zonalAnswerSchema);
  return (answer as unknown as ZonalRunAnswer | null) ?? NO_ZONAL;
}

/** Solves the market model of a stored run. The answer comes when the solve is done. */
export async function runZonalForRun(runId: string): Promise<ZonalRunAnswer> {
  const answer = await findUi(`scenarios/runs/${runId}/zonal`, zonalAnswerSchema, {
    method: "POST",
    timeoutMs: RUN_TIMEOUT_MS,
  });
  return (answer as unknown as ZonalRunAnswer | null) ?? NO_ZONAL;
}
