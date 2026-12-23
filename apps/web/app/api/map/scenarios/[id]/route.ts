// GET /api/map/scenarios/<runId>: one engine run for the live map.
import { z } from "zod";
import { getMapScenario } from "@/lib/server/map-scenarios";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = z.uuid().safeParse((await context.params).id);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const scenario = await getMapScenario(id.data);
    if (!scenario) return Response.json({ error: "The scenario does not exist." }, { status: 404 });
    return Response.json(scenario);
  } catch (error) {
    return scenarioErrorResponse("GET /api/map/scenarios/<id>", error);
  }
}
