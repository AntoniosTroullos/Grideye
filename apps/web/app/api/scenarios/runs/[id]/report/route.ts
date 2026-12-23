// GET /api/scenarios/runs/<id>/report: the stored PDF report of a scenario run, or null.
// POST makes the report once (scenario-report-v1: engine content and PDF, texts of the rules checked
// by code) and stores it; a second POST gives the stored report. The PDF is at .../report/pdf.
import type { ScenarioReportState } from "@grideye/shared";
import { z } from "zod";
import { createReport, getReportMeta } from "@/lib/server/scenario-reports";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";

/** The engine calculates in this request. */
export const maxDuration = 60;

async function runId(context: { params: Promise<{ id: string }> }) {
  return z.uuid().safeParse((await context.params).id);
}

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = await runId(context);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const answer: ScenarioReportState = { report: await getReportMeta(id.data) };
    return Response.json(answer);
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenarios/runs/<id>/report", error);
  }
}

export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = await runId(context);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const report = await createReport(id.data);
    if (!report) return Response.json({ error: "The run does not exist." }, { status: 404 });
    const answer: ScenarioReportState = { report };
    return Response.json(answer);
  } catch (error) {
    return scenarioErrorResponse("POST /api/scenarios/runs/<id>/report", error);
  }
}
