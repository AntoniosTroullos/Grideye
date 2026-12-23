// POST /api/refresh: asks the API to read the public sources that are due (`/v1/internal/refresh`). The API
// limits how often a source is read, so a call too many does nothing.
import { callApi, signedOutResponse } from "@/lib/server/api";

/** The API fits a refresh in its own time budget. */
export const maxDuration = 60;

export async function POST() {
  try {
    const response = await callApi("/v1/internal/refresh", { timeoutMs: 58_000 });
    const answer = (await response.json()) as { refreshed?: unknown };
    return Response.json({ refreshed: answer.refreshed === true });
  } catch (error) {
    return (
      signedOutResponse(error) ??
      Response.json({ error: "The refresh is not available now." }, { status: 503 })
    );
  }
}
