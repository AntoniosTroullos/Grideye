// GET /api/scenarios/runs: the newest stored scenario runs. No page lists them since the
// page of T7.13 is removed (2026-12-10). `?q=` searches them, `?limit=` (1-100,
// default 12) sets the number. It reads the database for each request.
import { scenarioRunListQuerySchema } from "@grideye/shared";
import { connection } from "next/server";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { listScenarioRuns } from "@/lib/server/scenarios";

export async function GET(request: Request) {
  await connection();
  const params = new URL(request.url).searchParams;
  const query = scenarioRunListQuerySchema.safeParse({
    q: params.get("q") ?? undefined,
    limit: params.get("limit") ?? undefined,
  });
  if (!query.success) {
    return Response.json(
      { error: "The search must be at most 200 characters, and the limit 1 to 100." },
      { status: 400 },
    );
  }
  try {
    return Response.json(await listScenarioRuns(query.data));
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenarios/runs", error);
  }
}
