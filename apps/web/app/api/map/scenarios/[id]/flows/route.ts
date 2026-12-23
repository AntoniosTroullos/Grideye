// GET /api/map/scenarios/<runId>/flows: the flow of every line of the
// grid model for one stored run (`flow-field-v2`), for the simulation on the live map. The first request
// for a run asks the engine and stores the answer; the next requests read the stored answer.
import { z } from "zod";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { getFlowFieldForRun } from "@/lib/server/scenarios";

/** The engine calculates in this request. */
export const maxDuration = 60;

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = z.uuid().safeParse((await context.params).id);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const answer = await getFlowFieldForRun(id.data);
    if (!answer) return Response.json({ error: "The scenario does not exist." }, { status: 404 });
    return Response.json(answer);
  } catch (error) {
    return scenarioErrorResponse("GET /api/map/scenarios/<id>/flows", error);
  }
}
