// GET /api/scenarios/runs/<id>: one stored scenario run with its result.
import { z } from "zod";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { getScenarioRun } from "@/lib/server/scenarios";

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = z.uuid().safeParse((await context.params).id);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const run = await getScenarioRun(id.data);
    if (!run) return Response.json({ error: "The run does not exist." }, { status: 404 });
    return Response.json(run);
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenarios/runs/<id>", error);
  }
}
