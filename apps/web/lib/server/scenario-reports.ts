// The PDF report of a scenario run (`scenario-report-v1`): the engine of the API makes and stores it.
import "server-only";
import { type ScenarioReportMeta, scenarioReportMetaSchema } from "@grideye/shared";
import { z } from "zod";
import { ApiError, callApi, findUi } from "./api";

const REPORT_TIMEOUT_MS = 60_000;
const stateSchema = z.object({ report: scenarioReportMetaSchema.omit({ pdfUrl: true }).nullable() });

/** The PDF has an address of this app, so that the browser opens it with the session of the person. */
function withUrl(
  runId: string,
  state: z.infer<typeof stateSchema> | null,
): ScenarioReportMeta | null {
  return state?.report
    ? { ...state.report, pdfUrl: `/api/scenarios/runs/${runId}/report/pdf` }
    : null;
}

export async function getReportMeta(runId: string): Promise<ScenarioReportMeta | null> {
  return withUrl(runId, await findUi(`scenarios/runs/${runId}/report`, stateSchema));
}

/** Makes the report, or gives the stored one. Null: no such run. */
export async function createReport(runId: string): Promise<ScenarioReportMeta | null> {
  return withUrl(
    runId,
    await findUi(`scenarios/runs/${runId}/report`, stateSchema, {
      method: "POST",
      timeoutMs: REPORT_TIMEOUT_MS,
    }),
  );
}

export async function getReportPdf(
  runId: string,
): Promise<{ pdf: Buffer; filename: string } | null> {
  const meta = await getReportMeta(runId);
  if (!meta) return null;
  try {
    const response = await callApi(`/v1/ui/scenarios/runs/${runId}/report/pdf`);
    return { pdf: Buffer.from(await response.arrayBuffer()), filename: meta.filename };
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
