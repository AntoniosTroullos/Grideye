// Query and call of the PDF report of a scenario run (scenario-report-v1). The stored report is a query;
// making it is a mutation (POST). No data fetch in `useEffect`.
// This module has no server-only and no client-only import.
import { type ScenarioReportState, scenarioReportStateSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";
import { ScenarioApiError } from "./scenarios";

const errorBodySchema = z.object({ error: z.string() });

async function call(path: string, init: RequestInit): Promise<ScenarioReportState> {
  const response = await fetch(path, init);
  if (!response.ok) {
    const body = errorBodySchema.safeParse(await response.json().catch(() => null));
    throw new ScenarioApiError(
      body.success ? body.data.error : `The report answered HTTP ${response.status}.`,
      response.status,
    );
  }
  return scenarioReportStateSchema.parse(await response.json());
}

const reportPath = (runId: string) => `/api/scenarios/runs/${runId}/report`;

export const scenarioReportApi = {
  /** Makes the report of a run once and stores it; a stored report comes back as it is. */
  create: (runId: string) => call(reportPath(runId), { method: "POST" }),
};

export const scenarioReportQueries = {
  /** The stored report of one run, or null. It changes only when this page makes it. */
  report: (runId: string) =>
    queryOptions({
      queryKey: queryKeys.scenarios.report(runId),
      queryFn: ({ signal }) => call(reportPath(runId), { signal }),
      staleTime: 60_000,
    }),
};
