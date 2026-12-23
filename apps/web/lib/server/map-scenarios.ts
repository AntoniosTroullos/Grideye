// The scenario picker of the live map: the stored runs that the map can draw (GET /v1/ui/scenarios/map).
import "server-only";
import { type MapScenarioDetail, type MapScenarioList, mapScenarioListSchema } from "@grideye/shared";
import { readUi } from "./api";
import { getScenarioRun } from "./scenarios";

export function listMapScenarios(): Promise<MapScenarioList> {
  return readUi("scenarios/map", mapScenarioListSchema);
}

export async function getMapScenario(runId: string): Promise<MapScenarioDetail | null> {
  const run = await getScenarioRun(runId);
  return run ? ({ run } as unknown as MapScenarioDetail) : null;
}
