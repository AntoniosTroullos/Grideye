// GET /api/scenario-chats: the stored chats of the Scenario Builder, the newest change
// first, for the full history (the dialog of the start page). It reads the database for each request.
import type { ScenarioChatListItem } from "@grideye/shared";
import { connection } from "next/server";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";
import { listScenarioChats } from "@/lib/server/scenario-chats";

/** The most chats that the history shows. The dialog searches them in the browser. */
const HISTORY_MAX = 200;

export async function GET() {
  await connection();
  try {
    const items: ScenarioChatListItem[] = await listScenarioChats(HISTORY_MAX);
    return Response.json({ items });
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenario-chats", error);
  }
}
