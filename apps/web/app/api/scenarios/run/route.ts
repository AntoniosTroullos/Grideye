// POST /api/scenarios/run: calculates one scenario in the engine, with the GRIDEYE event,
// the stored load and the weather forecast as inputs, and stores the run in the API.
import { scenarioRunBodySchema } from "@grideye/shared";
import { readBody, scenarioErrorResponse } from "@/lib/server/scenario-route";
import { runScenario } from "@/lib/server/scenarios";

/** The engine calculates in this request. */
export const maxDuration = 60;

export async function POST(request: Request) {
  const body = await readBody(request, scenarioRunBodySchema);
  if ("response" in body) return body.response;
  try {
    return Response.json(await runScenario(body.data));
  } catch (error) {
    return scenarioErrorResponse("POST /api/scenarios/run", error);
  }
}
