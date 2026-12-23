// POST /api/scenarios/draft: drafts of what-if scenarios for a request, an event, or the
// two together. The engine rules draft (`scenario-drafter-v1`). A draft holds inputs only; POST /api/scenarios/run calculates it.
import { scenarioDraftBodySchema } from "@grideye/shared";
import { readBody, scenarioErrorResponse } from "@/lib/server/scenario-route";
import { draftScenarios } from "@/lib/server/scenarios";

export async function POST(request: Request) {
  const body = await readBody(request, scenarioDraftBodySchema);
  if ("response" in body) return body.response;
  try {
    return Response.json(await draftScenarios(body.data));
  } catch (error) {
    return scenarioErrorResponse("POST /api/scenarios/draft", error);
  }
}
