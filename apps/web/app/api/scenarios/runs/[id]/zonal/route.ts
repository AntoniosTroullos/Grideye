// GET /api/scenarios/runs/<id>/zonal: the PyPSA zonal market model (zonal-pypsa-v1) of a stored
// scenario run. It starts by itself after each run; POST starts it again (for runs made before it).
import { z } from "zod";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { getZonalForRun, runZonalForRun } from "@/lib/server/scenarios";

/** The engine calculates in this request. */
export const maxDuration = 60;

async function runId(context: { params: Promise<{ id: string }> }) {
  return z.uuid().safeParse((await context.params).id);
}

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = await runId(context);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    return Response.json(await getZonalForRun(id.data));
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenarios/runs/<id>/zonal", error);
  }
}

export async function POST(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = await runId(context);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const answer = await runZonalForRun(id.data);
    if (answer.status === "none") {
      return Response.json({ error: "The run does not exist." }, { status: 404 });
    }
    return Response.json(answer);
  } catch (error) {
    return scenarioErrorResponse("POST /api/scenarios/runs/<id>/zonal", error);
  }
}
