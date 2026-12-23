// POST /api/scenarios/followup: one draft with the change that a short message asks for
// ("make it 5 data centres", "for 2 weeks"). The engine's rules make the change.
import { scenarioFollowupBodySchema } from "@grideye/shared";
import { readBody, scenarioErrorResponse } from "@/lib/server/scenario-route";
import { followUpScenario } from "@/lib/server/scenarios";

export async function POST(request: Request) {
  const body = await readBody(request, scenarioFollowupBodySchema);
  if ("response" in body) return body.response;
  try {
    return Response.json(await followUpScenario(body.data));
  } catch (error) {
    return scenarioErrorResponse("POST /api/scenarios/followup", error);
  }
}
