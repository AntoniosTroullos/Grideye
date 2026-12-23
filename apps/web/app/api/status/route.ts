// GET /api/status: the state that the top bar shows on each page (the events to act on now, the age of
// the data, the pipeline switch). Read-only, only with a session. `connection()` makes it run for each
// request: with Cache Components, a GET handler that reads no request data is prerendered at build time
// (guide "Route Handlers").
import { connection } from "next/server";
import { signedOutResponse } from "@/lib/server/api";
import { getSystemStatus } from "@/lib/server/status";

export async function GET() {
  await connection();
  try {
    return Response.json(await getSystemStatus());
  } catch (error) {
    const signedOut = signedOutResponse(error);
    if (signedOut) return signedOut;
    // One JSON log line. The client gets only a general text.
    console.error(
      JSON.stringify({
        level: "error",
        service: "web",
        route: "GET /api/status",
        msg: "the status read failed",
        error: error instanceof Error ? error.message : String(error),
      }),
    );
    return Response.json({ error: "The status is not available now." }, { status: 503 });
  }
}
