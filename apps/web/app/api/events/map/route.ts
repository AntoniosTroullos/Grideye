// GET /api/events/map: the active events with a point, for the map. The map shows no
// events since 2026-12-10 (user decision): the user decides later how the final events go on it.
// Read-only, only with a session. `connection()` makes it run for each request: with Cache Components, a GET
// handler that reads no request data is prerendered at build time (guide "Route Handlers").
import { connection } from "next/server";
import { signedOutResponse } from "@/lib/server/api";
import { listMapEvents } from "@/lib/server/events";

export async function GET() {
  await connection();
  try {
    return Response.json(await listMapEvents());
  } catch (error) {
    const signedOut = signedOutResponse(error);
    if (signedOut) return signedOut;
    // One JSON log line. The client gets only a general text.
    console.error(
      JSON.stringify({
        level: "error",
        service: "web",
        route: "GET /api/events/map",
        msg: "the map events failed",
        error: error instanceof Error ? error.message : String(error),
      }),
    );
    return Response.json({ error: "The events are not available now." }, { status: 503 });
  }
}
