// GET /api/map/scenarios: the scenario picker of the live map, the newest engine runs
// that the map can draw.
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { listMapScenarios } from "@/lib/server/map-scenarios";

export async function GET() {
  try {
    return Response.json(await listMapScenarios());
  } catch (error) {
    return scenarioErrorResponse("GET /api/map/scenarios", error);
  }
}
